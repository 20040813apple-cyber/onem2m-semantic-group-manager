"""Local dashboard adapter; all actions use the existing DynamicRuntime."""
import json
import re
import threading
import time
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


class Dashboard:
    def __init__(self, runtime):
        self.run = runtime
        self.action_lock = threading.Lock()
        self.last_mutation = 0.0
        self.last_dispatch = None
        self.actions = []

    def snapshot(self):
        r = self.run
        with r.lock:
            last = deepcopy(r.last or {})
            selection = last.get("selection", {})
            members = set(last.get("after", []))
            journal = [v for v in r.journal if v.get("event") == "reconcile"]
            stamp = journal[-1]["time"] if journal else 0
            devices = []
            for name, dev in sorted(r.sim.devices.items()):
                devices.append({"id":name.removeprefix(r.prefix), "name":name,
                    "type":dev.config.get("type"),"floor":dev.config.get("floor"),
                    "room":dev.config.get("room"),"operations":dev.config.get("operations"),
                    "format":dev.config.get("command_format"),"state":dev.state,
                    "member":dev.member in members,
                    "pending":selection.get("pending",{}).get(name),
                    "rejected":selection.get("rejected",{}).get(name)})
            changes = [deepcopy(x) for x in journal if x.get("changed")][-12:]
            return {"session":r.prefix,"group":r.updater.group.name,"healthy":r.healthy,
                    "busy":self.action_lock.locked(),"pending_update":self.last_mutation>stamp,
                    "selector":"MockSelector (temporary rule-based; not SPARQL)",
                    "task":deepcopy(r.reconciler.task),"interval":r.interval,"devices":devices,
                    "membership":sorted(members),"last":last,"last_reconcile_at":stamp,
                    "changes":changes,"acks":deepcopy(r.acks[-24:]),"ack_total":len(r.acks),
                    "last_dispatch":deepcopy(self.last_dispatch),"errors":deepcopy(r.errors[-10:]),
                    "actions":deepcopy(self.actions[-12:])}

    def _id(self, value):
        if not isinstance(value,str) or not re.fullmatch(r"ae_[0-9]{2,4}",value):
            raise ValueError("invalid AE ID")
        return value

    def action(self, data):
        if not isinstance(data,dict):
            raise ValueError("JSON object required")
        if not self.action_lock.acquire(blocking=False):
            raise RuntimeError("another action is running")
        try:
            action = data.get("action")
            r = self.run
            if action == "send":
                self.last_dispatch = r.dispatch(timeout=30)
                result={"success":self.last_dispatch["success"],"dispatch":self.last_dispatch}
            elif action == "add":
                with r.lock:
                    used = set(r.sim.devices)
                    number=8
                    while r.name(f"ae_{number:02d}") in used:
                        number+=1
                    name=f"ae_{number:02d}"
                    self.last_mutation=time.time()
                    r.add({"id":name,"type":"ClassroomLamp","floor":2,"room":"classroom",
                           "operations":["turnOff","turnOn"],"command_format":"empty-json"})
                result={"success":True,"device":name}
            elif action in ("modify","remove"):
                name=self._id(data.get("id"))
                with r.lock:
                    if r.name(name) not in r.sim.devices:
                        raise ValueError("AE not found")
                    self.last_mutation=time.time()
                    if action=="remove":
                        r.remove(name)
                    else:
                        field=data.get("field")
                        value=data.get("value")
                        if field=="floor" and (value is None or type(value) is int and value in (1,2)):
                            patch={"floor":value}
                        elif field=="command_format" and value in ("empty-json","legacy"):
                            patch={"command_format":value}
                        elif field=="turnOff" and type(value) is bool:
                            ops=list(r.sim.devices[r.name(name)].config.get("operations") or [])
                            patch={"operations":list(dict.fromkeys(ops+["turnOff"])) if value else [op for op in ops if op!="turnOff"]}
                        else:
                            raise ValueError("unsupported change")
                        r.modify(name,patch)
                result={"success":True,"device":name}
            else:
                raise ValueError("unknown action")
            self.actions.append({"time":time.time(),"action":action,"device":result.get("device"),"success":result["success"]})
            return result
        finally:
            self.action_lock.release()


def serve(dashboard, host, port, html_path):
    html=Path(html_path).read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def reply(self, data, status=200, mime="application/json; charset=utf-8"):
            if not isinstance(data,bytes):
                data=json.dumps(data,ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            path=urlsplit(self.path).path
            if path=="/":
                self.reply(html,mime="text/html; charset=utf-8")
            elif path=="/api/state":
                self.reply(dashboard.snapshot())
            else:
                self.reply({"error":"not found"},404)
        def do_POST(self):
            if urlsplit(self.path).path!="/api/action":
                self.reply({"error":"not found"},404); return
            if self.headers.get_content_type()!="application/json":
                self.reply({"error":"JSON required"},415); return
            # Same-origin browser actions only; do not enable CORS.
            origin=self.headers.get("Origin")
            host_header=self.headers.get("Host")
            if origin and (urlsplit(origin).scheme!="http" or urlsplit(origin).netloc!=host_header):
                self.reply({"error":"cross-origin action forbidden"},403); return
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=4096:
                    raise ValueError("invalid request length")
                self.reply(dashboard.action(json.loads(self.rfile.read(n))))
            except ValueError as exc:
                self.reply({"error":str(exc)},400)
            except Exception as exc:
                self.reply({"error":str(exc)},409)
        def log_message(self,*args):
            pass
    return ThreadingHTTPServer((host,port), Handler)
