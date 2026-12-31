import unittest
import json
import tempfile
from pathlib import Path
from src.dashboard import Dashboard
from src.sgm.runtime import DynamicRuntime
from src.sgm.tasks import validate_task
from test_week2 import FakeCSE,FakeServer,CONFIGS,TASK


class DashboardTests(unittest.TestCase):
    def test_dashboard_live_actions(self):
        c=FakeCSE()
        r=DynamicRuntime(c,TASK,"http://dashboard:9090/notify",interval=.2,server_factory=FakeServer)
        c.server=r.server
        r.start()
        self.addCleanup(r.close)
        for cfg in CONFIGS[:3]:
            r.add(cfg)
        r.wait_members(["ae_01","ae_02"],5)
        dash=Dashboard(r)
        self.assertEqual(len(dash.snapshot()["groups"][0]["members"]),2)
        dash.action({"action":"modify","id":"ae_03","field":"floor","value":2})
        r.wait_members(["ae_01","ae_02","ae_03"],5)
        self.assertEqual(len(dash.snapshot()["groups"][0]["members"]),3)
        result=dash.action({"action":"send"})
        self.assertTrue(result["success"])
        self.assertEqual(dash.snapshot()["ack_total"],3)
        dash.action({"action":"remove","id":"ae_02"})
        r.wait_members(["ae_01","ae_03"],5)
        self.assertEqual(dash.action({"action":"add"})["device"],"ae_08")
        r.wait_members(["ae_01","ae_03","ae_08"],5)
        dash.action({"action":"modify","id":"ae_08","field":"turnOff","value":False})
        r.wait_members(["ae_01","ae_03"],5)
        with self.assertRaises(ValueError):
            dash.action({"action":"remove","id":"../../other"})
        self.assertEqual(r.errors,[])

    def test_custom_devices_are_judged_saved_and_restored(self):
        store=Path(self.enterContext(tempfile.TemporaryDirectory()))/"custom.json"
        def session():
            c=FakeCSE()
            r=DynamicRuntime(c,TASK,"http://dashboard:9090/notify",interval=.2,server_factory=FakeServer)
            c.server=r.server
            r.start()
            self.addCleanup(r.close)
            return r,Dashboard(r,store)
        r,dash=session()
        base={"floor":2,"room":"classroom","command_format":"empty-json","operations":["turnOn","turnOff"]}
        add=lambda **kw:dash.action({"action":"add_custom","device":{**base,**kw}})
        add(id="desk_1",new_type="桌燈",parent="Lamp")
        add(id="proj_1",new_type="投影機",parent="Device")
        add(id="office_1",type="LEDPanel",room="office")
        add(id="third",type="LEDPanel",floor=3)
        self.assertEqual(add(type="LEDPanel",floor=None)["device"],"ae_08")
        r.wait_members(["desk_1"],5)
        r.wait_settled(r.mutated_at-.001,5)
        why={d["id"]:next((v["rejected"] or v["pending"] for v in d["groups"]),None) for d in dash.snapshot()["devices"]}
        self.assertEqual(why,{"desk_1":None,"proj_1":None,"office_1":"location_mismatch",
                              "third":"location_mismatch","ae_08":"missing_location"})
        for bad in ({"id":"desk_1","type":"LEDPanel"},{"id":"../x","type":"LEDPanel"},{"id":"sgm","type":"LEDPanel"},
                    {"type":"Nope"},{"type":"LEDPanel","floor":True},{"type":"LEDPanel","operations":["explode"]},
                    {"new_type":" ","parent":"Lamp"},{"new_type":"桌燈","parent":"Device"}):
            with self.assertRaises(ValueError,msg=str(bad)):
                add(**bad)
        dash.action({"action":"modify","id":"third","field":"floor","value":2})
        dash.action({"action":"remove","id":"office_1"})
        r.wait_members(["desk_1","third"],5)
        self.assertEqual(r.errors,[])
        r2,dash2=session()
        self.assertEqual(dash2.load_custom(),[])
        r2.wait_members(["desk_1","third"],5)
        self.assertEqual({d["id"] for d in dash2.snapshot()["devices"]},{"desk_1","proj_1","third","ae_08"})

    def test_unreadable_custom_file_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            store=Path(d)/"custom.json"
            store.write_text("{broken",encoding="utf-8")
            dash=Dashboard(None,store)
            self.assertEqual(len(dash.load_custom()),1)
            dash._save_custom()
            self.assertEqual(store.read_text(encoding="utf-8"),"{broken")

    def test_one_group_receives_turn_on_and_turn_off(self):
        task=json.loads((Path(__file__).resolve().parents[1]/"config/groups/1_light.json").read_text(encoding="utf-8"))
        c=FakeCSE()
        r=DynamicRuntime(c,task,"http://dashboard:9090/notify",interval=.2,server_factory=FakeServer)
        c.server=r.server
        r.start()
        self.addCleanup(r.close)
        for cfg in CONFIGS:
            r.add(cfg)
        r.wait_members(["ae_01","ae_02"],5)
        r.wait_settled(r.mutated_at-.001,5)
        dash=Dashboard(r)
        why={d["id"]:d["groups"][0]["rejected"] for d in dash.snapshot()["devices"] if d["groups"]}
        self.assertEqual((why["ae_05"],why["ae_07"]),("unsupported_operation","command_format_mismatch"))
        state=lambda:[r.sim.devices[r.name(n)].state for n in ("ae_01","ae_02")]
        self.assertTrue(dash.action({"action":"send","operation":"turnOff"})["success"])
        self.assertEqual(state(),["OFF","OFF"])
        self.assertTrue(dash.action({"action":"send","operation":"turnOn"})["success"])
        self.assertEqual(state(),["ON","ON"])
        self.assertEqual(list(r.manager.updaters),["light2fCls"])
        dash.action({"action":"modify","id":"ae_05","field":"turnOff","value":True})
        r.wait_members(["ae_01","ae_02","ae_05"],5)
        dash.action({"action":"modify","id":"ae_01","field":"turnOn","value":False})
        r.wait_members(["ae_02","ae_05"],5)
        r.drift("ae_02",{"operations":["turnOff"]})      # cannot turn on, description still says it can
        self.assertFalse(dash.action({"action":"send","operation":"turnOn"})["success"])
        r.wait_members(["ae_05"],5)
        with self.assertRaises(ValueError):
            dash.action({"action":"send","operation":"explode"})
        self.assertEqual(r.errors,[])

    def test_groups_are_separate_and_listed(self):
        root=Path(__file__).resolve().parents[1]
        groups=[json.loads(f.read_text(encoding="utf-8")) for f in sorted((root/"config/groups").glob("*.json"))]
        c=FakeCSE()
        r=DynamicRuntime(c,groups[0],"http://dashboard:9090/notify",interval=.2,server_factory=FakeServer,extra_tasks=groups[1:])
        c.server=r.server
        r.start()
        self.addCleanup(r.close)
        for cfg in CONFIGS+json.loads((root/"config/group_devices.json").read_text()):
            r.add(cfg)
        r.wait_members(["ae_01","ae_02"],5)
        r.wait_settled(r.mutated_at-.001,5)
        with tempfile.TemporaryDirectory() as d:
            # Stored before the class existed: "電扇" was a plain device then.
            store=Path(d)/"custom.json"
            base={"floor":2,"room":"classroom","command_format":"empty-json","operations":["turnOn","turnOff"]}
            store.write_text(json.dumps({"types":{"Custom_x":{"label":"電扇","parent":"Device"}},
                                         "devices":[{**base,"id":"my_fan","type":"Custom_x"}]}),encoding="utf-8")
            dash=Dashboard(r,store)
            self.assertEqual(dash.load_custom(),[])
            dash.action({"action":"add_custom","device":{**base,"id":"tablet","new_type":"平板","parent":"ITDevice"}})
        r.wait_settled(r.mutated_at-.001,5)
        snap=dash.snapshot()
        self.assertEqual({g["name"]:g["members"] for g in snap["groups"]},{"照明群組":["ae_01","ae_02"],
            "資訊設備群組":["pc_01","router_01","tablet"],"溫度群組":["ac_01","fan_01","my_fan"]})
        self.assertEqual(len({g["color"] for g in snap["groups"]}),3)
        dev={d["id"]:d["groups"][0] for d in snap["devices"]}
        self.assertEqual((dev["pc_02"]["group"],dev["pc_02"]["rejected"]),("it2fCls","command_format_mismatch"))
        self.assertEqual((dev["ae_04"]["group"],dev["ae_04"]["rejected"]),("temp2fCls","unsupported_operation"))
        self.assertTrue(dash.action({"action":"send","group":"it2fCls","operation":"turnOff"})["success"])
        off={d["id"] for d in dash.snapshot()["devices"] if d["state"]=="OFF"}
        self.assertEqual(off,{"pc_01","router_01","tablet"})
        with self.assertRaises(ValueError):
            dash.action({"action":"send","group":"nope","operation":"turnOff"})
        self.assertEqual(r.errors,[])

    def test_user_defined_groups(self):
        root=Path(__file__).resolve().parents[1]
        base=[json.loads(f.read_text(encoding="utf-8")) for f in sorted((root/"config/groups").glob("*.json"))]
        extra=json.loads((root/"config/group_devices.json").read_text())
        store=Path(self.enterContext(tempfile.TemporaryDirectory()))/"custom.json"
        def session():
            c=FakeCSE()
            r=DynamicRuntime(c,base[0],"http://dashboard:9090/notify",interval=.2,server_factory=FakeServer,extra_tasks=base[1:])
            c.server=r.server
            r.start()
            self.addCleanup(r.close)
            dash=Dashboard(r,store)
            self.assertEqual(dash.load_custom(),[])
            for cfg in extra:
                r.add(cfg)
            return c,r,dash
        def members(r,dash):
            r.wait_settled(max(r.mutated_at,dash.last_mutation)-.001,5)
            return {g["name"]:g["members"] for g in dash.snapshot()["groups"]}
        c,r,dash=session()
        form={"name":"電腦群組","color":"#2F7D32","include":["Computer"],"new_types":[],"floor":2,"room":"classroom","operations":["turnOn","turnOff"]}
        pcs=dash.action({"action":"add_group","group":form})["group"]
        safe=dash.action({"action":"add_group","group":{**form,"name":"安防群組","include":[],"new_types":["攝影機"],"room":None,"floor":3,"operations":["turnOn"]}})["group"]
        cam=next(t["id"] for t in dash.snapshot()["types"] if t["label"]=="攝影機")
        device={"floor":3,"room":"office","command_format":"empty-json","operations":["turnOn"]}
        dash.action({"action":"add_custom","device":{**device,"id":"cam_1","type":cam}})
        dash.action({"action":"add_custom","device":{**device,"id":"lock_1","new_type":"門鎖","parent":r.tasks[safe]["target_class"]}})
        got=members(r,dash)
        self.assertEqual((got["電腦群組"],got["安防群組"]),(["pc_01"],["cam_1","lock_1"]))
        self.assertEqual(got["資訊設備群組"],["pc_01","router_01"])        # overlapping groups both keep it
        self.assertEqual(sum(v["member"] for d in dash.snapshot()["devices"] if d["id"]=="pc_01" for v in d["groups"]),2)
        self.assertTrue(dash.action({"action":"send","group":pcs,"operation":"turnOff"})["success"])
        self.assertEqual({d["id"] for d in dash.snapshot()["devices"] if d["state"]=="OFF"},{"pc_01"})
        self.assertEqual({a["group"] for a in dash.snapshot()["acks"]},{pcs})
        with self.assertRaises(ValueError):
            dash.action({"action":"send","group":safe,"operation":"turnOff"})
        count=len(r.tasks)
        for bad in ({"name":"電腦群組"},{"name":" "},{"color":"red"},{"include":[]},{"include":["Nope"]},{"floor":None,"room":None},
                    {"operations":[]},{"floor":0},{"new_types":[""]}):
            with self.assertRaises(ValueError,msg=str(bad)):
                dash.action({"action":"add_group","group":{**form,"name":"新群組",**bad}})
        for tid in ("light2fCls","nope",None):
            with self.assertRaises(ValueError):
                dash.action({"action":"remove_group","group":tid})
        self.assertEqual(len(r.tasks),count)
        self.assertFalse(dash.snapshot()["pending_update"])
        self.assertEqual(r.errors,[])
        c2,r2,dash2=session()
        self.assertEqual(members(r2,dash2),got)
        dash2.action({"action":"remove_group","group":safe})
        left=members(r2,dash2)
        self.assertNotIn("安防群組",left)
        self.assertEqual(c2.get(r2.prefix+"grp_"+safe).rsc,"4004")
        self.assertEqual({d["id"]:d["groups"] for d in dash2.snapshot()["devices"] if d["id"] in ("cam_1","lock_1")},{"cam_1":[],"lock_1":[]})
        self.assertEqual(r2.errors,[])
        c3,r3,dash3=session()
        self.assertEqual(members(r3,dash3),left)

    def test_task_operation_forms(self):
        for bad in ({"operations":[]},{"operations":["turnOn","turnOn"]},{"operations":"turnOn"},{"operations":[1]}):
            task={k:v for k,v in TASK.items() if k!="operation"}
            with self.assertRaises(ValueError,msg=str(bad)):
                validate_task({**task,**bad})
        with self.assertRaises(ValueError):
            validate_task({**TASK,"operations":["turnOn"]})
