"""One process hosting the SGM, the simulated devices and the shared notification worker.

The SGM and the devices only exchange information through the CSE, as they do when
scripts.run_sgm and scripts.run_devices run separately.
"""
import queue
import threading
import time
import uuid
from copy import deepcopy
from urllib.parse import urlsplit
from .manager import SemanticGroupManager
from .selectors import SemanticSelector, SemanticOnlySelector
from .tasks import build_command
from ..device_simulator import DeviceSimulator
from ..notification_server import NotificationServer, notification_content
from ..om2m_client import content

METHODS = {"fixed": None, "semantic": SemanticOnlySelector, "full": SemanticSelector}


class DynamicRuntime:
    def __init__(self, client, task, callback, port=9090, interval=5, selector=None,
                 server_factory=NotificationServer, method="full", extra_tasks=()):
        self.client, self.interval, self.method = client, interval, method
        self.prefix = "w2_" + uuid.uuid4().hex[:8] + "_"
        self.callback = callback.rstrip("/") + "/" + self.prefix.rstrip("_")
        self.task = task           # default task; `tasks` also holds the extra ones, one group each
        self.tasks = {t["id"]: t for t in (task, *extra_tasks)}
        if selector is None and METHODS[method]:
            selector = METHODS[method]()
        self.manager = SemanticGroupManager(client, self.callback, list(self.tasks.values()), self.prefix, interval, selector)
        self.server = server_factory(port=port)
        self.sim = DeviceSimulator(client, self.callback)
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.worker = None
        self.acks = []
        self.mutated_at = 0.0      # end of the last device change, stamped before the SGM can react
        self.runtime_errors = []

    healthy = property(lambda self: self.manager.healthy)
    journal = property(lambda self: self.manager.journal)
    errors = property(lambda self: self.runtime_errors + self.manager.errors)
    last = property(lambda self: self.manager.results.get(self.task["id"]))
    updater = property(lambda self: self.manager.updaters[self.task["id"]])

    @property
    def group_name(self):
        return f"{self.prefix}grp_{self.task['id']}"

    def name(self, short):
        return self.prefix + short

    def member(self, short):
        return self.sim.devices[self.name(short)].member

    def start(self):
        self.client.get().require("2000")
        self.server.__enter__()
        try:
            self.manager.start()
            self.sim.native = self.manager.native
            self.worker = threading.Thread(target=self._loop, daemon=True)
            self.worker.start()
        except Exception:
            self.manager.close()
            self.server.__exit__(None, None, None)
            raise
        return self

    def _loop(self):
        own = urlsplit(self.callback).path.rstrip("/") + "/"
        while not self.stop_event.is_set():
            try:
                path, signal = self.server.events.get(timeout=.05)
                if path.startswith(own):
                    with self.lock:
                        self._route(path, signal)
            except queue.Empty:
                pass
            except Exception as exc:
                self.runtime_errors.append({"stage": "notification", "error": str(exc)})
            if self.method != "fixed":
                with self.lock:
                    self.manager.tick()

    def _route(self, path, signal):
        kind, name = self.manager.listener.classify(path)
        if kind != "cmd":
            if self.method != "fixed" and self.manager.handles(path):
                self.manager.handle(path, signal)
            return
        rep = notification_content(signal)
        if rep is None and name in self.sim.devices:
            r = self.client.latest(self.sim.devices[name].cmd)
            rep = r.data if r.rsc == "2000" else None
        if rep is not None:
            ack = self.sim.handle_command(name, rep)
            if ack:
                self.acks.append(ack)

    def add(self, config):
        with self.lock:
            cfg = deepcopy(config)
            cfg["id"] = self.name(cfg["id"])
            self.sim.add(cfg)
            self.mutated_at = time.time()

    def modify(self, short, patch):
        with self.lock:
            self.sim.modify(self.name(short), patch)
            self.mutated_at = time.time()

    def drift(self, short, patch):
        with self.lock:
            self.sim.drift(self.name(short), patch)
            self.mutated_at = time.time()

    def remove(self, short):
        with self.lock:
            self.sim.remove(self.name(short))
            self.mutated_at = time.time()

    def add_task(self, task):
        """Publish one more task; the SGM reads it from the CSE and creates its group."""
        with self.lock:
            self.manager.define_task(task)
            self.tasks[task["id"]] = task
            self.manager.mark_dirty()

    def remove_task(self, tid):
        if tid == self.task["id"]:
            raise ValueError("the default task cannot be removed")
        with self.lock:
            self.client.remove_if_present(f"{self.manager.ae}/tasks/task_{tid}")
            del self.tasks[tid]
            self.manager.mark_dirty()

    def fix_group(self, shorts):
        """Baseline "fixed": an operator picks the members once; nothing updates them later."""
        with self.lock:
            self.manager._load_tasks()
            self.updater.apply([self.member(s) for s in shorts])

    def members(self):
        """AE names (without prefix) currently in the <group>, read from the CSE."""
        with self.lock:
            uris = self.updater.members() or set()
        return {self._short(uri) for uri in uris}

    def _short(self, uri):
        return uri.rsplit("/", 2)[-2].removeprefix(self.prefix)

    def status(self):
        with self.lock:
            return {"healthy": self.healthy, "last": deepcopy(self.last), "errors": deepcopy(self.errors),
                    "states": {name: dev.state for name, dev in self.sim.devices.items()}}

    def wait_settled(self, since, timeout=30):
        """Wait for a complete decision that started after `since` (wall clock)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.lock:
                m = self.manager
                if m.healthy and m.reconcile_started >= since and m.dirty_since is None and self.server.events.empty():
                    return
            time.sleep(.02)
        raise RuntimeError("SGM did not settle: " + str(self.status()))

    def wait_members(self, expected, timeout=30):
        start = time.monotonic()
        while time.monotonic()-start < timeout:
            with self.lock:
                wanted = {self.member(n) for n in expected if self.name(n) in self.sim.devices}
                if len(wanted) == len(set(expected)) and self.healthy and self.last is not None \
                        and set(self.last["after"]) == wanted:
                    return {"observed_ms": round((time.monotonic()-start)*1000, 2),
                            "reconcile": deepcopy(self.last)}
            time.sleep(.05)
        raise RuntimeError("membership did not converge: " + str(self.status()))

    def dispatch(self, timeout=20, preflight=True, operation=None, task_id=None):
        """One POST of `operation` (default: the task's first) to the task's group fanOutPoint; success is judged by the devices' own ACKs."""
        command = build_command(self.tasks[task_id or self.task["id"]], uuid.uuid4().hex, operation)
        with self.lock:
            if preflight and self.method != "fixed":
                # Reconcile current reality even if a discovery event was missed.
                self.manager.reconcile("pre-dispatch")
            updater = self.manager.updaters[task_id or self.task["id"]]
            expected = updater.members() or set()
            if not expected:
                return {"command_id": None, "expected": [], "acks": [], "success": True, "skipped": "empty_group"}
            response = updater.group.send_command(command)
            members = {uri.rsplit("/", 2)[-2] for uri in expected}
            alive = members & set(self.sim.devices)
        start = time.monotonic()
        while time.monotonic()-start < timeout:
            with self.lock:
                if {a["ae_id"] for a in self.acks if a["command_id"] == command["command_id"]} >= alive:
                    break
            time.sleep(.02)
        with self.lock:
            seen = [a for a in self.acks if a["command_id"] == command["command_id"]]
            unexpected = []
            for name in set(self.sim.devices)-members:
                r = self.client.latest(self.sim.devices[name].cmd)
                if r.rsc != "4004" and content(r.require("2000")).get("command_id") == command["command_id"]:
                    unexpected.append(name)
        passed = ({a["ae_id"] for a in seen} == members and all(a["status"] == "success" for a in seen) and not unexpected)
        return {"command_id": command["command_id"], "expected": sorted(members), "acks": seen,
                "unexpected": unexpected, "dispatch_response": response, "success": passed,
                "wait_ms": round((time.monotonic()-start)*1000, 2)}

    def close(self):
        self.stop_event.set()
        if self.worker:
            self.worker.join()
        cleanup = []
        try:
            for path in [self.group_name, *sorted(self.sim.owned)]:
                try:
                    self.client.remove_if_present(path)
                except Exception as exc:
                    cleanup.append({"path": path, "error": str(exc)})
            cleanup += self.manager.close()
        finally:
            self.server.__exit__(None, None, None)
        return cleanup
