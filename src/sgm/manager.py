"""Semantic Group Manager: listener -> matcher -> compatibility checker -> group updater.

Resource tree owned by the SGM (all names get `prefix` in isolated test sessions):
  sgm/tasks/task_<id>   task definitions (JSON contentInstance)
  sgm/pending_<id>      AEs that cannot be judged yet, with the missing information
  sgm/log               membership changes and execution failures with timestamps
  sub_sgm_newae         CSEBase subscription
  grp_<id>              the managed <group>
"""
import time
from urllib.parse import urlsplit
from rdflib import Graph
from .descriptors import ONLY_LATEST, native_supported
from .event_listener import EventListener
from .group_updater import GroupUpdater
from .reconciler import Reconciler
from .selectors import SemanticSelector
from .tasks import validate_task
from ..notification_server import notification_content
from ..om2m_client import AE, CNT, CIN, cin, content

ADMIN_AE = "admin_sgm"
COALESCE = .1      # seconds during which further events join the same update
# Failures that contradict the published description; others are only logged.
CAPABILITY_FAILURES = {"unsupported_operation", "command_format_mismatch", "invalid_parameters", "not_implemented"}


class SemanticGroupManager:
    def __init__(self, client, callback, tasks=(), prefix="", interval=5, selector=None):
        if interval <= 0:
            raise ValueError("interval must be positive")
        self.client, self.prefix, self.interval = client, prefix, interval
        self.callback = callback.rstrip("/")
        self.initial_tasks = [validate_task(t) for t in tasks]
        self.ae = prefix + "sgm"
        self.selector = selector or SemanticSelector()
        self.listener = EventListener(client, self.callback, prefix + "sub_sgm_newae")
        self.reconciler = Reconciler(client, prefix, self.selector, {self.ae, prefix + ADMIN_AE})
        self.tasks = {}
        self.updaters = {}
        self.results = {}
        self.pending_written = {}
        self.journal = []
        self.errors = []
        self.healthy = False
        self.native = False
        self.known = set()
        self.profiles = []
        self.dirty_since = None    # wall clock of the first event not yet handled
        self.due = 0.0
        self.next_tick = 0.0
        self.reconcile_started = 0.0

    # --- resources -----------------------------------------------------------
    def _ensure(self, parent, name, ty=CNT, body=None):
        path = f"{parent}/{name}".lstrip("/")
        r = self.client.get(path)
        if r.rsc == "4004":
            key = "m2m:ae" if ty == AE else "m2m:cnt"
            self.client.create(parent, ty, {key: {"rn": name, **(body or {})}}).require("2001")
        else:
            r.require("2000")
        return path

    def start(self):
        self._ensure("", self.ae, AE, {"api": "N.sgm", "rr": True, "poa": [self.callback]})
        for name in ("tasks", "log"):
            self._ensure(self.ae, name)
        self.native = native_supported(self.client, self.ae)
        for task in self.initial_tasks:
            self.define_task(task)
        self.journal.append({"event": "root_subscription", "net": self.listener.subscribe(), "native_smd": self.native})
        self.listener.watch_tasks(self.ae + "/tasks")

    def define_task(self, task):
        """What an admin AE does: store the task definition; the SGM picks it up."""
        validate_task(task)
        path = self._ensure(self.ae + "/tasks", "task_" + task["id"], body=ONLY_LATEST)
        latest = self.client.latest(path)
        if latest.rsc != "2000" or content(latest.data) != task:
            self.client.create(path, CIN, cin(task)).require("2001")

    def _load_tasks(self):
        found = self.client.get(self.ae + "/tasks?fu=1&ty=3").require("2000")["m2m:uril"] or []
        tasks = {}
        for uri in found:
            name = uri.rstrip("/").rsplit("/", 1)[-1]
            if not name.startswith("task_"):
                continue
            path = f"{self.ae}/tasks/{name}"
            self.listener.watch_tasks(path)
            r = self.client.latest(path)
            if r.rsc == "4004":
                continue
            try:
                task = validate_task(content(r.require("2000")))
                if "task_" + task["id"] != name:
                    raise ValueError("task id does not match its container")
                tasks[task["id"]] = task
            except (ValueError, KeyError, TypeError) as exc:
                self._error("task", f"{name}: {exc}")
                if name[5:] in self.tasks:     # keep the last valid definition
                    tasks[name[5:]] = self.tasks[name[5:]]
        for gone in set(self.tasks) - set(tasks):
            self.updaters.pop(gone).apply([])
            self.results.pop(gone, None)
            self.pending_written.pop(gone, None)
            self.client.remove_if_present(f"{self.ae}/pending_{gone}")
        for tid in tasks:
            if tid not in self.updaters:
                self.updaters[tid] = GroupUpdater(self.client, f"{self.prefix}grp_{tid}", "task:" + tid)
                self._ensure(self.ae, "pending_" + tid, body=ONLY_LATEST)
        self.tasks = tasks

    # --- events --------------------------------------------------------------
    def _error(self, stage, message):
        if not self.errors or self.errors[-1]["error"] != message:
            self.errors.append({"stage": stage, "error": message, "time": time.time()})

    def mark_dirty(self):
        # Coalesce bursts without postponing indefinitely.
        if self.dirty_since is None:
            self.dirty_since = time.time()
            self.due = time.monotonic() + COALESCE

    def handles(self, path):
        base = urlsplit(self.callback).path.rstrip("/")
        return path.startswith(base + "/") and self.listener.classify(path)[0] in ("root", "ae", "desc", "task", "ack")

    def handle(self, path, signal):
        kind, name = self.listener.classify(path)
        if kind != "ack":
            self.mark_dirty()
            return
        rep = notification_content(signal)
        if rep is None:
            r = self.client.latest(name + "/ack")
            rep = r.data if r.rsc == "2000" else None
        if rep is not None:
            ack = content(rep)
            if isinstance(ack, dict) and ack.get("status") == "failed":
                self.execution_failed(name, ack)

    def execution_failed(self, name, ack):
        """A member could not execute: record why and decide again whether it may stay."""
        reason, operation = str(ack.get("reason")), ack.get("operation")
        versions = {p.name: p.version for p in self.profiles}
        if reason in CAPABILITY_FAILURES and name in versions and getattr(self.selector, "uses_feedback", True):
            self.reconciler.quarantine[(name, operation)] = (reason, versions[name])
        self._log({"event": "execution_failed", "ae": name, "operation": operation,
                   "command_id": ack.get("command_id"), "reason": reason})
        self.mark_dirty()

    def tick(self):
        now = time.monotonic()
        dirty = self.dirty_since is not None and now >= self.due
        if not dirty and now < self.next_tick:
            return
        try:
            self.reconcile("event" if dirty else "periodic")
        except Exception as exc:
            self._error("reconcile", str(exc))
        self.next_tick = time.monotonic() + self.interval

    # --- decision ------------------------------------------------------------
    def reconcile(self, reason):
        self.healthy = False
        self.reconcile_started = time.time()
        event_at, self.dirty_since = self.dirty_since, None
        self._load_tasks()
        self.profiles = self.reconciler.scan()
        names = {p.name for p in self.profiles}
        for gone in self.known - names:
            self.listener.forget(gone)
        for p in self.profiles:
            # New AEs at once; existing subscriptions are re-checked on the periodic pass.
            if p.name not in self.known or reason != "event":
                self._watch(p)
            elif p.native is not None and f"{p.name}/desc/{self.listener.name}" not in self.listener.seen:
                self._watch(p)
        self.known = names
        for tid, task in self.tasks.items():
            result = self.reconciler.reconcile(reason, self.profiles, task, self.updaters[tid])
            result["time"] = time.time()
            result["event_at"] = event_at
            result["latency_ms"] = round((result["time"] - event_at) * 1000, 2) if event_at else None
            self.results[tid] = result
            self.journal.append({"event": "reconcile", **result})
            self._publish(tid, result)
        self.healthy = True
        return self.results

    def _watch(self, profile):
        try:
            self.listener.watch(profile.name, profile.native)
        except RuntimeError as exc:
            self._error("subscription", str(exc))

    def _publish(self, tid, result):
        pending = result["selection"]["pending"]
        if self.pending_written.get(tid) != pending:
            self.client.create(f"{self.ae}/pending_{tid}", CIN,
                               cin({"time": result["time"], "pending": pending})).require("2001")
            self.pending_written[tid] = dict(pending)
        if result["changed"]:
            self._log({"event": "membership_changed", "group": self.updaters[tid].group.name,
                       **{k: result[k] for k in ("task", "reason", "added", "removed", "after",
                                                 "event_at", "latency_ms", "reconcile_ms")}})

    def _log(self, entry):
        entry = {"time": time.time(), **entry}
        try:
            self.client.create(self.ae + "/log", CIN, cin(entry)).require("2001")
        except RuntimeError as exc:
            self._error("log", str(exc))

    # --- semantic query within a group (TS-0034 7.5) ----------------------------
    def query_group(self, tid, sparql, members=None):
        """Run SPARQL over the ontology plus the descriptions of the group's current members only."""
        members = self.updaters[tid].members() or () if members is None else members
        names = {uri.removeprefix(self.client.member("")).split("/")[0] for uri in members}
        graph = Graph()
        graph += self.selector.matcher.ontology
        for p in self.reconciler.scan():
            if p.name in names and p.graph is not None:
                graph += p.graph
        return [[None if v is None else str(v) for v in row] for row in graph.query(sparql)]

    def close(self, clean=True):
        """clean=False keeps groups and logs, only removing subscriptions to this process."""
        problems = []
        targets = [u.group.name for u in self.updaters.values()] + [self.ae] if clean else []
        for path in targets:
            try:
                self.client.remove_if_present(path)
            except Exception as exc:
                problems.append({"path": path, "error": str(exc)})
        try:
            self.listener.unregister()
        except Exception as exc:
            problems.append({"path": "subscriptions", "error": str(exc)})
        return problems
