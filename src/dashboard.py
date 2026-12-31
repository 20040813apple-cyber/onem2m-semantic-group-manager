"""Local dashboard adapter; all actions use the existing DynamicRuntime."""
import hashlib
import json
import os
import re
import threading
import time
import uuid
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from rdflib import Literal, RDF, RDFS
from .sgm.profiles import IOT, iri
from .sgm.tasks import operations, validate_task

ROOMS = ("classroom", "office", None)
FORMATS = ("empty-json", "legacy")
OPERATIONS = ("turnOn", "turnOff")
COLORS = ("#b86e00", "#2563c9", "#a8327e", "#2f7d32", "#7a4fc9", "#0b7f8a", "#5b6b75")     # used when a group defines none


class Dashboard:
    def __init__(self, runtime, store=None):
        self.run = runtime
        self.store = Path(store) if store else None    # JSON file keeping the user-defined devices
        self.custom = set()          # short names of user-defined devices
        self.custom_types = {}       # class name -> {"label", "parent"}
        self.custom_groups = {}      # group id -> ids of the device classes it includes
        self.sent = {}               # command id -> group id
        self.unloaded_groups = []
        self.unloaded = []           # stored devices that could not be restored; never dropped silently
        self.action_lock = threading.Lock()
        self.last_mutation = 0.0
        self.last_dispatch = {}      # group id -> result
        self.actions = []

    # --- user-defined devices ---------------------------------------------------
    @property
    def ontology(self):
        return self.run.manager.selector.matcher.ontology

    def types(self):
        """Every device class in the ontology, for the form and the device cards."""
        g, found = self.ontology, []
        for cls in g.transitive_subjects(RDFS.subClassOf, IOT.Device):
            if cls == IOT.Device:
                continue
            labels = {str(v.language): str(v) for v in g.objects(cls, RDFS.label) if isinstance(v, Literal)}
            name = str(cls).removeprefix(str(IOT))
            if name in {self.run.tasks[tid]["target_class"] for tid in self.custom_groups}:
                continue        # stands for a user-defined group, not for a kind of device
            found.append({"id": name, "label": labels.get("zh") or next(iter(labels.values()), name),
                          "group": self._group_of(name)})
        return sorted(found, key=lambda t: (t["group"] is None, t["group"] or "", t["label"]))

    @staticmethod
    def _label(value, what, limit=30):
        value = value.strip() if isinstance(value, str) else ""
        if not 1 <= len(value) <= limit or not value.isprintable():
            raise ValueError(f"{what}需為 1～{limit} 個字")
        return value

    def _define_type(self, label, parent, reuse=False):
        """Add a class to this session's ontology; the SGM code itself does not change."""
        label = self._label(label, "新類型名稱")
        if parent not in {"Device", *(t["target_class"] for t in self.run.tasks.values())}:
            raise ValueError("請選擇新類型屬於哪個群組")
        for t in self.types():
            if t["label"] == label:
                if t["group"] != self._group_of(parent) and not reuse:
                    raise ValueError(f"類型「{label}」已存在，但分類不同")
                return t["id"]
        name = "Custom_" + hashlib.sha256(label.encode()).hexdigest()[:10]
        self._add_class(name, label, parent)
        self.custom_types[name] = {"label": label, "parent": parent}
        return name

    def _add_class(self, name, label, parent):
        for triple in ((iri(name), RDF.type, RDFS.Class), (iri(name), RDFS.subClassOf, iri(parent)),
                       (iri(name), RDFS.label, Literal(label, lang="zh"))):
            self.ontology.add(triple)

    # --- user-defined groups ------------------------------------------------------
    def _add_group(self, d):
        """A group is a class covering the chosen device types plus an ordinary SGM task."""
        if not isinstance(d, dict):
            raise ValueError("缺少群組資料")
        name = self._label(d.get("name"), "群組名稱", 20)
        if name in {t.get("name") for t in self.run.tasks.values()}:
            raise ValueError(f"群組「{name}」已存在")
        if len(self.run.tasks) >= 12:
            raise ValueError("最多 12 個群組，請先刪除不需要的群組")
        color, include, new, ops = d.get("color"), d.get("include"), d.get("new_types") or [], d.get("operations")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("群組顏色不正確")
        known = {t["id"]: t["label"] for t in self.types()}
        if not isinstance(include, list) or any(i not in known for i in include) or not isinstance(new, list) or len(new) > 20:
            raise ValueError("設備類型不正確")
        new = [self._label(v, "新類型名稱") for v in new]
        if not include and not new:
            raise ValueError("請至少選擇一種設備類型")
        if not self._floor_ok(d.get("floor")) or d.get("room") not in ROOMS:
            raise ValueError("樓層或空間不正確")
        location = {k: d[k] for k in ("floor", "room") if d.get(k) is not None}
        if not location:
            raise ValueError("樓層和空間至少要指定一項")
        if not isinstance(ops, list) or not ops or any(op not in OPERATIONS for op in ops):
            raise ValueError("請至少選擇一種操作")
        by_label = {label: i for i, label in known.items()}
        include = list(dict.fromkeys(include + [by_label.get(v) or self._define_type(v, "Device") for v in new]))
        known = {t["id"]: t["label"] for t in self.types()}
        tid = "g_" + uuid.uuid4().hex[:8]
        place = [f"{location['floor']} 樓"] if "floor" in location else []
        place += [{"classroom": "教室", "office": "辦公室"}[location["room"]]] if "room" in location else []
        task = {"id": tid, "name": name, "color": color.lower(),
                "description": "".join(place) + "：" + "、".join(known[i] for i in include),
                "target_class": "Group_" + tid[2:], "location": location,
                "operations": [op for op in ("turnOff", "turnOn") if op in ops],
                "command_template": {"format": "empty-json", "parameters": {}}}
        self._publish_group(task, include)
        return tid

    def _publish_group(self, task, include):
        validate_task(task)
        self._add_class(task["target_class"], task["name"], "Device")
        for cls in include:
            self.ontology.add((iri(cls), RDFS.subClassOf, iri(task["target_class"])))
        self.run.add_task(task)
        self.custom_groups[task["id"]] = include

    def _remove_group(self, tid):
        if not isinstance(tid, str) or tid not in self.custom_groups:
            raise ValueError("只能刪除自行新增的群組")
        cls = self.run.tasks[tid]["target_class"]
        self.run.remove_task(tid)
        del self.custom_groups[tid]
        self.last_dispatch.pop(tid, None)
        for name, info in self.custom_types.items():
            if info["parent"] == cls:       # keep the type, it just loses its category
                info["parent"] = "Device"
                self.ontology.add((iri(name), RDFS.subClassOf, IOT.Device))
        self.ontology.remove((iri(cls), None, None))
        self.ontology.remove((None, None, iri(cls)))

    def _free_name(self):
        number = 8
        while self.run.name(f"ae_{number:02d}") in self.run.sim.devices:
            number += 1
        return f"ae_{number:02d}"

    def _custom_config(self, d):
        if not isinstance(d, dict):
            raise ValueError("缺少設備資料")
        name = self._id(d["id"]) if d.get("id") else self._free_name()
        if name in ("sgm", "admin_sgm", "sub_sgm_newae") or name.startswith("grp_"):
            raise ValueError("此名稱由系統保留，請換一個")
        if self.run.name(name) in self.run.sim.devices:
            raise ValueError(f"設備名稱 {name} 已存在")
        floor, ops = d.get("floor"), d.get("operations")
        if not self._floor_ok(floor):
            raise ValueError("樓層需為 1～99 的整數，或留空代表未知")
        if d.get("room") not in ROOMS or d.get("command_format") not in FORMATS:
            raise ValueError("空間或指令格式不正確")
        if not isinstance(ops, list) or any(op not in OPERATIONS for op in ops):
            raise ValueError("支援的操作不正確")
        # Checked last: defining a type is the only step with a side effect.
        if d.get("new_type") is not None:
            kind = self._define_type(d["new_type"], d.get("parent"))
        elif d.get("type") in {t["id"] for t in self.types()}:
            kind = d["type"]
        else:
            raise ValueError("請選擇設備類型")
        return {"id": name, "type": kind, "floor": floor, "room": d["room"] if d.get("room") else None,
                "operations": [op for op in OPERATIONS if op in ops], "command_format": d["command_format"]}

    @staticmethod
    def _floor_ok(value):
        return value is None or type(value) is int and 1 <= value <= 99

    def load_custom(self):
        """Restore the groups and devices defined in earlier sessions; returns the problems found."""
        if not self.store or not self.store.exists():
            return []
        try:
            saved = json.loads(self.store.read_text(encoding="utf-8"))
            types, devices, groups = dict(saved["types"]), list(saved["devices"]), list(saved.get("groups", []))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            path, self.store = self.store, None     # leave the unreadable file untouched
            return [f"{path}: {exc}（本次不會儲存自訂內容）"]
        problems, renamed = [], {}
        with self.run.lock:
            # A type may belong to a user-defined group, so types under "Device" and the groups come first.
            for own_group in (False, True):
                for old, info in types.items():
                    try:
                        if info["parent"].startswith("Group_") == own_group:
                            # A class built in since then wins over the stored one.
                            renamed[old] = self._define_type(info["label"], info["parent"], reuse=True)
                    except Exception as exc:
                        problems.append(f"{info}: {exc}")
                if own_group:
                    break
                for g in groups:
                    try:
                        # Types belonging to the group itself are linked to it when they are defined.
                        include = [renamed.get(i, i) for i in g["include"]]
                        self._publish_group(g["task"], include)
                    except Exception as exc:
                        self.unloaded_groups.append(g)
                        problems.append(f"{g}: {exc}")
            for d in devices:
                try:
                    self.run.add(self._custom_config({**d, "type": renamed.get(d["type"], d["type"])}))
                    self.custom.add(d["id"])
                except Exception as exc:
                    self.unloaded.append(({d["type"]: types[d["type"]]} if isinstance(d, dict) and d.get("type") in types else {}, d))
                    problems.append(f"{d}: {exc}")
        return problems

    def _save_custom(self):
        if not self.store:
            return
        types = dict(self.custom_types)
        devices = [{**self.run.sim.devices[self.run.name(name)].config, "id": name} for name in sorted(self.custom)]
        for extra, d in self.unloaded:
            types.update(extra)
            devices.append(d)
        groups = [{"task": self.run.tasks[tid], "include": include} for tid, include in self.custom_groups.items()]
        temp = self.store.with_suffix(".tmp")
        temp.write_text(json.dumps({"types": types, "devices": devices, "groups": groups + self.unloaded_groups},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.store)

    def _above(self, cls):
        return set(self.ontology.transitive_objects(iri(cls), RDFS.subClassOf)) if cls else set()

    def _groups_of(self, cls):
        """Every group whose target class covers this device class; groups may overlap."""
        above = self._above(cls)
        return [tid for tid, t in self.run.tasks.items() if iri(t["target_class"]) in above]

    def _group_of(self, cls):
        return next(iter(self._groups_of(cls)), None)

    def snapshot(self):
        r = self.run
        with r.lock:
            results = {tid: deepcopy(r.manager.results.get(tid) or {}) for tid in r.tasks}
            journal = [v for v in r.journal if v.get("event") == "reconcile"]
            stamp = journal[-1]["time"] if journal else 0
            devices = []
            for name, dev in sorted(r.sim.devices.items()):
                short = name.removeprefix(r.prefix)
                verdicts = []
                for tid in self._groups_of(dev.config.get("type")):
                    chosen = results[tid].get("selection", {})
                    verdicts.append({"group": tid, "member": dev.member in results[tid].get("after", []),
                                     "pending": chosen.get("pending", {}).get(name),
                                     "rejected": chosen.get("rejected", {}).get(name)})
                devices.append({"id": short, "name": name, "type": dev.config.get("type"),
                    "floor": dev.config.get("floor"), "room": dev.config.get("room"),
                    "operations": dev.config.get("operations"), "format": dev.config.get("command_format"),
                    "state": dev.state, "custom": short in self.custom,
                    "member": any(v["member"] for v in verdicts), "groups": verdicts,
                    "lighting": IOT.Lamp in self._above(dev.config.get("type"))})
            groups = []
            for i, (tid, task) in enumerate(r.tasks.items()):
                color = str(task.get("color", ""))
                kinds = self.custom_groups.get(tid) or [task["target_class"]]
                groups.append({"id": tid, "custom": tid in self.custom_groups,
                    "lighting": all(IOT.Lamp in self._above(k) for k in kinds), "name": str(task.get("name") or task.get("description") or tid),
                    "description": str(task.get("description", "")), "target_class": task["target_class"],
                    "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else COLORS[i % len(COLORS)],
                    "resource": f"{r.prefix}grp_{tid}", "operations": operations(task),
                    "members": sorted(r._short(uri) for uri in results[tid].get("after", [])),
                    "last_dispatch": deepcopy(self.last_dispatch.get(tid))})
            changes = [deepcopy(x) for x in journal if x.get("changed")][-12:]
            return {"session": r.prefix, "healthy": r.healthy, "busy": self.action_lock.locked(),
                    "pending_update": self.last_mutation > stamp, "selector": r.manager.selector.label,
                    "interval": r.interval, "groups": groups, "devices": devices, "types": self.types(),
                    "last_reason": journal[-1]["reason"] if journal else None, "last_reconcile_at": stamp,
                    "reconcile_ms": sum(res.get("reconcile_ms") or 0 for res in results.values()),
                    "changes": changes, "acks": [{**a, "group": self.sent.get(a["command_id"])} for a in r.acks[-24:]], "ack_total": len(r.acks),
                    "errors": deepcopy(r.errors[-10:]), "actions": deepcopy(self.actions[-12:])}

    def _id(self, value):
        if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,29}",value):
            raise ValueError("設備名稱需以英文字母開頭，只能用英文、數字和底線，最多 30 字")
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
                tid = data.get("group") or r.task["id"]
                if not isinstance(tid, str) or tid not in r.tasks:
                    raise ValueError("unknown group")
                sent = r.dispatch(timeout=30, operation=data.get("operation"), task_id=tid)
                self.last_dispatch[tid] = sent
                self.sent[sent["command_id"]] = tid
                result={"success":sent["success"],"dispatch":sent}
            elif action == "add":
                with r.lock:
                    name=self._free_name()
                    self.last_mutation=time.time()
                    r.add({"id":name,"type":"ClassroomLamp","floor":2,"room":"classroom",
                           "operations":["turnOff","turnOn"],"command_format":"empty-json"})
                result={"success":True,"device":name}
            elif action == "add_custom":
                with r.lock:
                    cfg=self._custom_config(data.get("device"))
                    name=cfg["id"]
                    self.last_mutation=time.time()
                    r.add(cfg)
                    self.custom.add(name)
                    self._save_custom()
                result={"success":True,"device":name}
            elif action in ("add_group","remove_group"):
                with r.lock:
                    started=time.time()
                    if action=="add_group":
                        tid=self._add_group(data.get("group"))
                    else:
                        tid=data.get("group")
                        self._remove_group(tid)
                    self.last_mutation=started      # a refused request changes nothing
                    self._save_custom()
                result={"success":True,"group":tid}
            elif action in ("modify","remove"):
                name=self._id(data.get("id"))
                with r.lock:
                    if r.name(name) not in r.sim.devices:
                        raise ValueError("AE not found")
                    self.last_mutation=time.time()
                    if action=="remove":
                        r.remove(name)
                        self.custom.discard(name)
                    else:
                        field=data.get("field")
                        value=data.get("value")
                        if field=="floor" and self._floor_ok(value):
                            patch={"floor":value}
                        elif field=="command_format" and value in FORMATS:
                            patch={"command_format":value}
                        elif field in OPERATIONS and type(value) is bool:
                            ops=list(r.sim.devices[r.name(name)].config.get("operations") or [])
                            patch={"operations":list(dict.fromkeys(ops+[field])) if value else [op for op in ops if op!=field]}
                        else:
                            raise ValueError("unsupported change")
                        r.modify(name,patch)
                    self._save_custom()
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
