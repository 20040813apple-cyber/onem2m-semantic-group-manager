import json
import time
import unittest
from src.om2m_client import CIN, cin, content
from src.sgm.profiles import parse_profile, render_profile
from src.sgm.runtime import DynamicRuntime
from src.sgm.selectors import SemanticOnlySelector, SemanticSelector
from src.sgm.tasks import validate_task
from scripts.compare_methods import run_method, summarize
from test_week2 import ROOT, TASK, FakeCSE, FakeServer

SCENARIO = json.loads((ROOT/"config/experiment_scenario.json").read_text(encoding="utf-8"))
BASE = {"id": "a", "type": "ClassroomLamp", "floor": 2, "room": "classroom",
        "operations": ["turnOff"], "command_format": "empty-json"}


def judge(patch=None, task=TASK, drop=(), rdf=None, selector=None):
    """Verdict for one device: "eligible" or the rejection/pending reason."""
    config = {k: v for k, v in {**BASE, **(patch or {})}.items() if k not in drop}
    text = rdf or render_profile(config, "/cse/a/cmd")
    s = (selector or SemanticSelector()).select([parse_profile("a", "/cse/a/cmd", text)], task)
    if s.eligible:
        return "eligible"
    return ("rejected:" + s.rejected["a"]) if s.rejected else ("pending:" + s.pending["a"])


class DecisionTests(unittest.TestCase):
    def test_different_terms_of_one_class(self):
        for kind in ("ClassroomLamp", "LEDPanel", "Lamp", "urn:vendor:acme:Troffer"):
            self.assertEqual(judge({"type": kind}), "eligible", kind)
        self.assertEqual(judge({"type": "AirConditioner"}), "rejected:type_mismatch")
        self.assertEqual(judge({"type": "Gizmo"}), "pending:unknown_class")

    def test_device_cannot_redefine_ontology(self):
        rdf = render_profile({**BASE, "type": "AirConditioner"}, "/cse/a/cmd").replace("</rdf:RDF>",
            '<rdf:Description rdf:about="urn:iot:AirConditioner"><rdfs:subClassOf xmlns:rdfs='
            '"http://www.w3.org/2000/01/rdf-schema#" rdf:resource="urn:iot:Lamp"/></rdf:Description></rdf:RDF>')
        self.assertIn("subClassOf", rdf)
        self.assertEqual(judge(rdf=rdf), "rejected:type_mismatch")

    def test_location_by_place_or_literal(self):
        place = lambda p: judge({"place": p}, drop=("floor", "room"))
        self.assertEqual(place("Room201"), "eligible")
        self.assertEqual(place("Room101"), "rejected:location_mismatch")
        self.assertEqual(place("Office205"), "rejected:location_mismatch")
        self.assertEqual(place("Nowhere"), "pending:missing_location")

    def test_missing_information_is_pending_unless_already_excluded(self):
        self.assertEqual(judge(drop=("floor",)), "pending:missing_location")
        self.assertEqual(judge(drop=("room",)), "pending:missing_location")
        self.assertEqual(judge({"floor": 1}, drop=("room",)), "rejected:location_mismatch")
        self.assertEqual(judge({"type": "AirConditioner"}, drop=("floor",)), "rejected:type_mismatch")
        self.assertEqual(judge(drop=("type",)), "pending:missing_type")
        self.assertEqual(judge(drop=("operations",)), "pending:missing_operations")
        self.assertEqual(judge(drop=("command_format",)), "pending:missing_command_format")

    def test_input_names_and_types(self):
        task = {**TASK, "operation": "setLevel",
                "command_template": {"format": "empty-json", "parameters": {"level": 30}}}
        level = lambda inputs: judge({"operations": ["setLevel"], "inputs": {"setLevel": inputs}}, task)
        self.assertEqual(level({"level": "integer"}), "eligible")
        self.assertEqual(level({"level": "string"}), "rejected:input_type_mismatch")
        self.assertEqual(level({"brightness": "integer"}), "rejected:input_name_mismatch")
        self.assertEqual(level({"level": "integer", "fade": "integer"}), "rejected:input_name_mismatch")
        self.assertEqual(judge({"inputs": {"turnOff": {"delay": "integer"}}}), "rejected:input_name_mismatch")

    def test_semantic_only_baseline_ignores_compatibility(self):
        for patch in ({"operations": []}, {"command_format": "legacy"}):
            self.assertEqual(judge(patch, selector=SemanticOnlySelector()), "eligible")
        self.assertEqual(judge({"floor": 1}, selector=SemanticOnlySelector()), "rejected:location_mismatch")

    def test_invalid_tasks(self):
        for patch in ({"id": "a/b"}, {"location": {}}, {"location": {"floor": "2"}}, {"target_class": "x> } #"},
                      {"command_template": {"format": "f"}}):
            with self.assertRaises(ValueError):
                validate_task({**TASK, **patch})


class ManagerTests(unittest.TestCase):
    def start(self, method="full", interval=.3, native=False):
        c = FakeCSE()
        c.native = native
        r = DynamicRuntime(c, TASK, "http://app:9090/notify", interval=interval, server_factory=FakeServer, method=method)
        c.server = r.server
        r.start()
        self.addCleanup(r.close)
        return c, r

    def latest(self, c, path):
        return content(c.latest(path).require("2000"))

    def test_resource_tree_pending_and_log(self):
        c, r = self.start()
        r.add(BASE)
        r.add({k: v for k, v in {**BASE, "id": "b"}.items() if k != "floor"})
        r.wait_members(["a"], 5)
        p = r.prefix
        for path in ("sgm", "sgm/log", "sgm/tasks/task_off2fCls", "sgm/pending_off2fCls", "sub_sgm_newae",
                     "grp_off2fCls", "a/sub_sgm", "a/desc/sub_sgm"):
            self.assertIn(p + path, c.resources)
        r.wait_settled(time.time(), 5)
        self.assertEqual(self.latest(c, p + "sgm/pending_off2fCls")["pending"], {p + "b": "missing_location"})
        grp = c.resources[p + "grp_off2fCls"][1]["m2m:grp"]
        self.assertEqual((grp["mt"], grp["csy"], grp["lbl"]), (3, 1, ["task:off2fCls"]))
        r.modify("b", {"floor": 2})
        r.wait_members(["a", "b"], 5)
        r.wait_settled(time.time(), 5)
        self.assertEqual(self.latest(c, p + "sgm/pending_off2fCls")["pending"], {})
        log = self.latest(c, p + "sgm/log")
        self.assertEqual((log["event"], log["added"]), ("membership_changed", [c.member(p + "b/cmd")]))
        self.assertGreaterEqual(log["latency_ms"], 0)
        self.assertEqual(r.errors, [])

    def test_failed_ack_removes_member_until_description_changes(self):
        c, r = self.start()
        r.add(BASE)
        r.add({**BASE, "id": "b"})
        r.wait_members(["a", "b"], 5)
        r.drift("a", {"command_format": "legacy"})
        self.assertFalse(r.dispatch(3)["success"])
        r.wait_members(["b"], 5)
        self.assertEqual(r.last["selection"]["pending"][r.name("a")], "execution_failed:command_format_mismatch")
        logs = [content(b) for n, (ty, b) in c.resources.items() if ty == CIN and n.startswith(r.prefix + "sgm/log/")]
        self.assertEqual([(e["ae"], e["reason"]) for e in logs if e["event"] == "execution_failed"],
                         [(r.name("a"), "command_format_mismatch")])
        self.assertTrue(r.dispatch(3)["success"])
        r.modify("a", {"command_format": "empty-json"})
        r.wait_members(["a", "b"], 5)
        self.assertTrue(r.dispatch(3)["success"])

    def test_second_task_defined_and_removed_through_cse(self):
        c, r = self.start()
        r.add({**BASE, "operations": ["turnOff", "setLevel"], "inputs": {"setLevel": {"level": "integer"}}})
        r.wait_members(["a"], 5)
        r.manager.define_task({**TASK, "id": "dim2fCls", "operation": "setLevel",
                               "command_template": {"format": "empty-json", "parameters": {"level": 30}}})
        group, end = r.prefix + "grp_dim2fCls", time.time() + 5
        while group not in c.resources and time.time() < end:
            time.sleep(.05)
        self.assertEqual(c.resources[group][1]["m2m:grp"]["lbl"], ["task:dim2fCls"])
        c.delete(r.prefix + "sgm/tasks/task_dim2fCls")
        while group in c.resources and time.time() < end:
            time.sleep(.05)
        self.assertNotIn(group, c.resources)
        self.assertIn(r.group_name, c.resources)

    def test_events_alone_update_the_group(self):
        c, r = self.start(interval=60)
        r.wait_settled(0, 3)      # the start-up pass is the only periodic one
        r.add(BASE)
        self.assertEqual(r.wait_members(["a"], 3)["reconcile"]["reason"], "event")
        r.modify("a", {"floor": 1})
        r.wait_members([], 3)
        r.modify("a", {"floor": 2})
        r.wait_members(["a"], 3)
        r.remove("a")
        r.wait_members([], 3)

    def test_native_semantic_descriptor(self):
        c, r = self.start(interval=60, native=True)
        self.assertTrue(r.manager.native)
        r.add(BASE)
        r.wait_members(["a"], 3)
        self.assertIn("m2m:smd", c.resources[r.name("a/desc")][1])
        r.modify("a", {"floor": 1})
        r.wait_members([], 3)

    def test_cse_answers_with_resource_ids_and_drops_deleted_members(self):
        c, r = self.start()
        c.normalize = True
        r.add(BASE)
        r.add({**BASE, "id": "b"})
        r.wait_members(["a", "b"], 5)
        r.remove("a")
        r.wait_members(["b"], 5)
        self.assertEqual([x["removed"] for x in r.journal if x.get("removed")], [[c.member(r.name("a/cmd"))]])

    def test_query_limited_to_group_members(self):
        c, r = self.start()
        r.add(BASE)
        r.add({**BASE, "id": "b", "floor": 1})
        r.wait_members(["a"], 5)
        rows = r.manager.query_group("off2fCls", "SELECT ?d WHERE { ?d <urn:iot:commandContainer> ?c }")
        self.assertEqual(rows, [["urn:device:" + r.name("a")]])

    def test_broken_descriptor_does_not_stop_others(self):
        c, r = self.start()
        r.add(BASE)
        r.add({**BASE, "id": "b"})
        r.wait_members(["a", "b"], 5)
        c.create(r.name("b/desc"), CIN, cin({"format": "application/rdf+xml", "rdf": "<broken"}))
        r.wait_members(["a"], 5)
        self.assertEqual(r.last["selection"]["pending"][r.name("b")], "invalid_descriptor")

    def test_three_methods_on_the_same_scenario(self):
        result = {}
        for method in ("fixed", "semantic", "full"):
            c, r = self.start(method, interval=.5)
            rows = run_method(r, SCENARIO, 5)
            result[method] = summarize(rows)
            self.assertEqual(r.errors, [], method)
            if method == "full":
                # Only the unpublished change is invisible until the first failed ACK.
                self.assertEqual([x["stage"] for x in rows if x["members"] != x["expected"]], ["drift"])
        self.assertEqual(result["full"]["recall"], 1)
        self.assertEqual(result["full"]["incompatible_sent"], 1)
        self.assertLess(result["full"]["incompatible_sent"], result["semantic"]["incompatible_sent"])
        self.assertLess(result["fixed"]["recall"], 1)
        print(json.dumps(result, indent=1))
