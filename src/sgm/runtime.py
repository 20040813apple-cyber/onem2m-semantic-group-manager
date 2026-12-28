"""One process owns simulator, notification worker and periodic reconciler."""
import queue
import threading
import time
import uuid
from copy import deepcopy
from urllib.parse import urlsplit
from .event_listener import EventListener
from .group_updater import GroupUpdater
from .reconciler import Reconciler
from .mock_selector import MockSelector
from ..device_simulator import DeviceSimulator
from ..notification_server import NotificationServer, notification_content


class DynamicRuntime:
    def __init__(self, client, task, callback, port=9090, interval=5, selector=None, server_factory=NotificationServer):
        if interval <= 0:
            raise ValueError("interval must be positive")
        self.client, self.interval = client, interval
        self.prefix = "w2_" + uuid.uuid4().hex[:8] + "_"
        self.callback = callback.rstrip("/") + "/" + self.prefix.rstrip("_")
        self.server = server_factory(port=port)
        self.sim = DeviceSimulator(client, self.callback)
        self.listener = EventListener(client, self.callback, self.prefix + "sub")
        self.updater = GroupUpdater(client, self.prefix + "grp")
        self.reconciler = Reconciler(client, self.prefix, task, selector if selector is not None else MockSelector(), self.updater)
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.worker = None
        self.last = None
        self.healthy = False
        self.journal = []
        self.acks = []
        self.errors = []

    def name(self, short):
        return self.prefix + short

    def start(self):
        self.client.get().require("2000")
        self.server.__enter__()
        try:
            events = self.listener.subscribe()
            self.journal.append({"event":"root_subscription","net":events})
            self.worker = threading.Thread(target=self._loop, daemon=True)
            self.worker.start()
        except Exception:
            self.server.__exit__(None,None,None)
            raise
        return self

    def _reconcile(self, reason):
        self.healthy = False
        result = self.reconciler.reconcile(reason)
        self.last = result
        self.healthy = True
        self.journal.append({"event":"reconcile","time":time.time(), **result})
        return result

    def _loop(self):
        next_tick = time.monotonic()
        dirty = False
        due = 0.0
        while not self.stop_event.is_set():
            try:
                path, signal = self.server.events.get(timeout=.15)
                if not path.startswith(urlsplit(self.callback).path.rstrip("/") + "/"):
                    continue
                kind, name = self.listener.classify(path)
                if kind == "cmd":
                    with self.lock:
                        rep = notification_content(signal)
                        if rep is None and name in self.sim.devices:
                            r = self.client.latest(name + "/cmd")
                            rep = r.data if r.rsc == "2000" else None
                        if rep is not None:
                            ack = self.sim.handle_command(name, rep)
                            if ack:
                                self.acks.append(ack)
                elif kind in ("root","desc"):
                    # Coalesce bursts without postponing indefinitely.
                    if not dirty:
                        due = time.monotonic() + .1
                    dirty = True
            except queue.Empty:
                pass
            except Exception as exc:
                self.errors.append({"stage":"notification","error":str(exc)})
            now = time.monotonic()
            if now >= next_tick or (dirty and now >= due):
                with self.lock:
                    try:
                        self._reconcile("event" if dirty else "periodic")
                    except Exception as exc:
                        self.healthy = False
                        self.errors.append({"stage":"reconcile","error":str(exc)})
                dirty = False
                next_tick = time.monotonic() + self.interval

    def add(self, config):
        with self.lock:
            cfg = deepcopy(config)
            cfg["id"] = self.name(cfg["id"])
            self.sim.add(cfg)

    def modify(self, short, patch):
        with self.lock:
            self.sim.modify(self.name(short), patch)

    def remove(self, short):
        with self.lock:
            self.sim.remove(self.name(short))

    def status(self):
        with self.lock:
            return {"healthy":self.healthy,"last":deepcopy(self.last),"errors":deepcopy(self.errors),
                    "states":{name:dev.state for name,dev in self.sim.devices.items()}}

    def wait_members(self, expected, timeout=30):
        wanted = {self.client.member(self.name(n) + "/cmd") for n in expected}
        start = time.monotonic()
        while time.monotonic()-start < timeout:
            with self.lock:
                if self.healthy and self.last is not None and set(self.last["after"]) == wanted:
                    return {"observed_ms":round((time.monotonic()-start)*1000,2),
                            "reconcile":deepcopy(self.last)}
            time.sleep(.1)
        raise RuntimeError("membership did not converge: " + str(self.status()))

    def dispatch(self, timeout=20):
        # Reconcile current reality even if a discovery event was missed.
        with self.lock:
            result = self._reconcile("pre-dispatch")
            expected = set(result["after"])
            if not expected:
                return {"command_id":None,"expected":[],"acks":[],"success":True,"skipped":"empty_group"}
            task = self.reconciler.task
            command = {"command_id":uuid.uuid4().hex,"operation":task["operation"],"parameters":task["parameters"]}
            response = self.updater.group.send_command(command)
            members = {uri.rsplit("/",2)[-2] for uri in expected}
        seen = []
        start = time.monotonic()
        while time.monotonic()-start < timeout:
            with self.lock:
                seen = [a for a in self.acks if a["command_id"]==command["command_id"]]
                if {a["ae_id"] for a in seen} >= members:
                    break
            time.sleep(.1)
        # Check latest non-member command resource as well as returned ACKs; no other command is dispatched concurrently.
        with self.lock:
            seen = [a for a in self.acks if a["command_id"]==command["command_id"]]
            unexpected = []
            from ..om2m_client import content
            for name in set(self.sim.devices)-members:
                r = self.client.latest(name+"/cmd")
                if r.rsc == "2000" and content(r.data).get("command_id")==command["command_id"]:
                    unexpected.append(name)
                elif r.rsc != "2000" and r.rsc != "4004":
                    r.require("2000")
        passed = ({a["ae_id"] for a in seen} == members and all(a["status"]=="success" for a in seen) and not unexpected)
        return {"command_id":command["command_id"],"expected":sorted(members),"acks":seen,
                "unexpected":unexpected,"dispatch_response":response,"success":passed,
                "wait_ms":round((time.monotonic()-start)*1000,2)}

    def close(self):
        self.stop_event.set()
        if self.worker:
            self.worker.join()
        cleanup = []
        try:
            for path in [self.updater.group.name, *sorted(self.sim.owned)]:
                try:
                    self.client.remove_if_present(path)
                except Exception as exc:
                    cleanup.append({"path":path,"error":str(exc)})
            try:
                self.listener.unregister()
            except Exception as exc:
                cleanup.append({"path":self.listener.subscription,"error":str(exc)})
        finally:
            self.server.__exit__(None,None,None)
        return cleanup
