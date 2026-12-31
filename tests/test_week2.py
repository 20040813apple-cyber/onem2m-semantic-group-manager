import unittest
import json
import queue
from pathlib import Path
from copy import deepcopy
from urllib.parse import urlsplit
from src.om2m_client import Response, AE, CNT, CIN, GRP, SUB, SMD
from src.sgm.profiles import render_profile, parse_profile
from src.sgm.selectors import SemanticSelector
from src.sgm.runtime import DynamicRuntime
from scripts.experiment_runner import execute_cases

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = json.loads((ROOT/"config/dynamic_devices.json").read_text())
TASK = json.loads((ROOT/"config/dynamic_task.json").read_text())


class FakeServer:
    def __init__(self, port):
        self.events = queue.Queue()
    def __enter__(self):
        return self
    def __exit__(self,*args):
        pass


class FakeCSE:
    """In-memory fake for orchestration tests; not an OM2M implementation."""
    def __init__(self):
        self.resources = {}
        self.server = None
        self.counter = 0
        self.emit = True
        self.stale_ack_latest = False
        self.corrupt_exact_ack = False
        self.native = False
        self.normalize = False
    def member(self,name):
        return "/in-cse/in-name/" + name
    def response(self,code,data=None):
        return Response({"2000":200,"2001":201,"2002":200,"2004":200,"4004":404,"5001":501}[code],code,deepcopy(data))
    def get(self,path=""):
        if not path:
            return self.response("2000",{})
        if path == "?fu=1&ty=2":
            return self.response("2000",{"m2m:uril":[self.member(n) for n,(ty,b) in self.resources.items() if ty==AE]})
        if path.endswith("/la"):
            return self.latest(path[:-3])
        if path.endswith("?fu=1&ty=3"):
            parent = path.split("?")[0]
            return self.response("2000",{"m2m:uril":[self.member(n) for n,(ty,b) in self.resources.items()
                                                    if ty==CNT and n.startswith(parent+"/")]})
        if path == "?fu=1&ty=24":
            return self.response("2000",{"m2m:uril":[self.member(n) for n,(ty,b) in self.resources.items() if ty==SMD]})
        item = self.resources.get(path)
        if item and self.corrupt_exact_ack and "/ack/cin_" in path:
            body = deepcopy(item[1])
            body["m2m:cin"]["con"] = '{"command_id":"wrong"}'
            return self.response("2000",body)
        if item and self.normalize and item[0]==GRP:
            body = deepcopy(item[1])
            body["m2m:grp"]["mid"] = [self.resources[u.removeprefix(self.member(""))][1]["m2m:cnt"]["ri"]
                                      for u in body["m2m:grp"]["mid"] if u.removeprefix(self.member("")) in self.resources]
            return self.response("2000",body)
        return self.response("2000",item[1]) if item else self.response("4004")
    def notify(self,parent,rep):
        if not self.emit:
            return
        for path,(ty,body) in list(self.resources.items()):
            if ty==SUB and path.rpartition("/")[0]==parent:
                url=body["m2m:sub"]["nu"][0]
                self.server.events.put((urlsplit(url).path,{"m2m:nev":{"m2m:rep":deepcopy(rep)}}))
    def create(self,path,ty,body):
        if path.endswith("/fopt"):
            group=self.resources[path[:-5]][1]["m2m:grp"]
            responses=[]
            for uri in group["mid"]:
                r=self.create(uri.removeprefix(self.member("")),CIN,body)
                responses.append({"m2m:rsc":int(r.rsc),"m2m:pc":r.data})
            return self.response("2000",{"m2m:agr":{"m2m:rsp":responses}})
        if ty==SMD and not self.native:
            return self.response("5001")
        if path and path not in self.resources:
            return self.response("4004")
        b=deepcopy(body)
        key=next(iter(b))
        if ty==CIN:
            self.counter+=1
            b[key]["rn"]="cin_"+str(self.counter)
        name=b[key]["rn"]
        full=path+"/"+name if path else name
        if full in self.resources:
            raise RuntimeError("duplicate")
        if ty==CNT:
            b[key]["ri"]="cnt"+str(len(self.resources))
        if ty==GRP:
            b[key]["cnm"]=len(b[key]["mid"])
            b[key]["mtv"]=True
        self.resources[full]=(ty,b)
        if ty!=SUB:
            self.notify(path,b)
        return self.response("2001",b)
    def update(self,path,body):
        ty,b=self.resources[path]
        if ty==SMD:
            self.counter+=1
            b["m2m:smd"].update(body["m2m:smd"], lt=str(self.counter))
            self.notify(path,b)
            return self.response("2004",b)
        b["m2m:grp"].update(body["m2m:grp"])
        b["m2m:grp"]["cnm"]=len(b["m2m:grp"]["mid"])
        return self.response("2004",b)
    def delete(self,path):
        if path not in self.resources:
            return self.response("4004")
        for name in list(self.resources):
            if name==path or name.startswith(path+"/"):
                del self.resources[name]
        self.notify(path.rpartition("/")[0],{})
        return self.response("2002")
    def remove_if_present(self,path):
        self.delete(path)
    def latest(self,path):
        matches=[b for name,(ty,b) in self.resources.items() if ty==CIN and name.rpartition("/")[0]==path]
        # Model a stale /la alias when multiple ACKs share the same creation second.
        if self.stale_ack_latest and path.endswith("/ack") and len(matches) > 1:
            return self.response("2000",matches[0])
        return self.response("2000",matches[-1]) if matches else self.response("4004")


class SelectorTests(unittest.TestCase):
    def profiles(self):
        return [parse_profile(c["id"],"/base/"+c["id"]+"/cmd",render_profile(c,"/base/"+c["id"]+"/cmd")) for c in CONFIGS]
    def test_baseline_eligible_and_pending(self):
        s=SemanticSelector().select(self.profiles(),TASK)
        self.assertEqual(s.eligible,["/base/ae_01/cmd","/base/ae_02/cmd"])
        self.assertEqual(s.pending,{"ae_06":"missing_location"})
        self.assertEqual(s.rejected["ae_05"],"unsupported_operation")
        self.assertEqual(s.rejected["ae_07"],"command_format_mismatch")
    def test_wrong_target_rejected(self):
        with self.assertRaises(ValueError):
            parse_profile("a","/base/b/cmd",render_profile(CONFIGS[0],"/base/a/cmd"))
    def test_explicit_empty_operations_distinct_from_missing(self):
        c={**CONFIGS[0],"operations":[]}
        profile=parse_profile("a","/base/a/cmd",render_profile(c,"/base/a/cmd"))
        self.assertEqual(SemanticSelector().select([profile],TASK).rejected["a"],"unsupported_operation")


class RuntimeTests(unittest.TestCase):
    def make_runtime(self):
        c=FakeCSE()
        r=DynamicRuntime(c,TASK,"http://app:9090/notify",interval=.3,server_factory=FakeServer)
        c.server=r.server
        r.start()
        self.addCleanup(r.close)
        return c,r
    def test_seven_dynamic_cases(self):
        c,r=self.make_runtime()
        c.stale_ack_latest=True
        cases=execute_cases(r,CONFIGS,timeout=5)
        self.assertEqual(len(cases),7)
        self.assertTrue(all(item["command"]["success"] for item in cases))
        self.assertEqual(cases[-1]["command"]["skipped"],"empty_group")
        self.assertEqual(r.errors,[])
    def test_exact_ack_verification_detects_corruption(self):
        c,r=self.make_runtime()
        r.add(CONFIGS[0])
        r.wait_members(["ae_01"],5)
        c.corrupt_exact_ack=True
        result=r.dispatch(timeout=.5)
        self.assertFalse(result["success"])
        self.assertEqual(result["acks"],[])
        self.assertTrue(any("ACK stored content mismatch" in e["error"] for e in r.errors))
    def test_periodic_recovers_missed_descriptor_event(self):
        c,r=self.make_runtime()
        c.emit=False
        r.add(CONFIGS[0])
        r.wait_members(["ae_01"],5)
        r.modify("ae_01",{"floor":1})
        result=r.wait_members([],5)
        self.assertEqual(result["reconcile"]["reason"],"periodic")
        c.emit=True
    def test_cleanup_preserves_unrelated_resource(self):
        c,r=self.make_runtime()
        c.create("",AE,{"m2m:ae":{"rn":"unrelated"}})
        r.add(CONFIGS[0]);r.wait_members(["ae_01"],5)
        self.assertEqual(r.close(),[])
        self.assertIn("unrelated",c.resources)
        self.assertFalse(any(n.startswith(r.prefix) for n in c.resources))
