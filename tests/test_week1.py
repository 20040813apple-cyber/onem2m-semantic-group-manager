import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from src.om2m_client import OM2MClient, Response, cin, content, GRP, CIN, CNT, AE
from src.group_manager import GroupManager
from src.device_ae import DeviceAE
from src.notification_server import notification_content

ROOT = Path(__file__).resolve().parents[1]


class ClientTests(unittest.TestCase):
    @patch("src.om2m_client.urlopen")
    def test_http_headers_and_payload(self, open_url):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.code = 201
        response.headers = {"X-M2M-RSC": "2001"}
        response.read.return_value = b'{"m2m:cin":{"ri":"123"}}'
        open_url.return_value = response
        c = OM2MClient("http://localhost:8080/~/in-cse/in-name", "test")
        result = c.create("ae_01/cmd", CIN, cin({"command_id":"1"}))
        req = open_url.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.full_url, c.base + "/ae_01/cmd")
        self.assertEqual(req.get_header("Content-type"), "application/json;ty=4")
        self.assertEqual(req.get_header("X-m2m-origin"), "test")
        self.assertTrue(req.get_header("X-m2m-ri"))
        self.assertEqual(content(json.loads(req.data)), {"command_id":"1"})
        self.assertEqual(result.require("2001")["m2m:cin"]["ri"], "123")

    def test_response_failure_not_success(self):
        with self.assertRaises(RuntimeError):
            Response(500, "2001", {}).require("2001")
        with self.assertRaises(RuntimeError):
            Response(200, "4004", {}).require("2000")

    def test_resource_ids(self):
        self.assertEqual(OM2MClient("http://x/~/in-cse/in-name").member("/ae_01/cmd"), "/in-cse/in-name/ae_01/cmd")


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.create.return_value = Response(201, "2001", {})
        self.client.update.return_value = Response(200, "2004", {})
        self.client.get.return_value = Response(200, "2000", {"m2m:grp":{"cnm":1}})
        self.client.delete.return_value = Response(200, "2002", {})
        self.g = GroupManager(self.client)

    def test_group_resource_type_and_unique_members(self):
        self.g.create_group(["/a/cmd", "/a/cmd"])
        path, ty, body = self.client.create.call_args.args
        self.assertEqual((path, ty), ("", GRP))
        self.assertEqual(body["m2m:grp"]["mt"], CNT)
        self.assertEqual(body["m2m:grp"]["mid"], ["/a/cmd"])
        self.assertEqual(body["m2m:grp"]["csy"], 1)

    def test_replace_not_append(self):
        self.g.update_members(["/b/cmd"])
        self.client.update.assert_called_once_with("grp_off2fCls", {"m2m:grp":{"mid":["/b/cmd"]}})

    def test_fanout_and_delete(self):
        command = {"command_id":"abc", "operation":"turnOff", "parameters":{}}
        self.g.send_command(command)
        path, ty, body = self.client.create.call_args.args
        self.assertEqual((path, ty), ("grp_off2fCls/fopt", CIN))
        self.assertEqual(content(body), command)
        self.g.delete_group()
        self.client.delete.assert_called_once_with("grp_off2fCls")


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.create.return_value = Response(201, "2001", {})
        self.dev = DeviceAE(self.client, {"id":"ae_01","operations":["turnOff","turnOn"]})

    def test_registration_and_descriptor_fallback(self):
        self.dev.register()
        self.dev.create_resources()
        self.assertEqual([c.args[1] for c in self.client.create.call_args_list], [AE,CNT,CNT])
        self.assertEqual(self.dev.describe(ROOT/"semantics/devices/ae_01.rdf"), "container-fallback")
        path, ty, body = self.client.create.call_args.args
        self.assertEqual((path, ty), ("ae_01/desc", CIN))
        self.assertEqual(content(body)["format"], "application/rdf+xml")
        ElementTree.fromstring(content(body)["rdf"])

    def test_operation_success_and_duplicate(self):
        cmd = {"command_id":"1","operation":"turnOff","parameters":{}}
        ack = self.dev.execute_command(cmd)
        self.assertEqual((ack["status"],ack["state"]), ("success","OFF"))
        self.assertEqual(self.dev.execute_command(cmd), ack)
        self.dev.send_ack(ack)
        self.assertEqual(content(self.client.create.call_args.args[2]), ack)

    def test_failure_does_not_change_state(self):
        cmd = {"command_id":"2","operation":"turnOff","parameters":{"wrong":1}}
        self.assertEqual(self.dev.execute_command(cmd)["reason"], "invalid_parameters")
        self.assertEqual(self.dev.state, "ON")
        cmd = {"command_id":"3","operation":"other","parameters":{}}
        self.assertEqual(self.dev.execute_command(cmd)["reason"], "unsupported_operation")
        self.assertEqual(self.dev.state, "ON")

    def test_notification_variants(self):
        rep = cin({"command_id":"1"})
        self.assertEqual(notification_content({"m2m:nev":{"m2m:rep":rep}}), rep)
        self.assertEqual(notification_content({"nev":{"rep":rep}}), rep)
        self.assertIsNone(notification_content({}))

    def test_device_rdf_files_match_configs(self):
        for cfg in json.loads((ROOT/"config/devices.json").read_text()):
            root = ElementTree.parse(ROOT/f"semantics/devices/{cfg['id']}.rdf").getroot()
            ns = {"iot":"urn:iot:"}
            self.assertEqual(root.find(".//iot:floor", ns).text, str(cfg["floor"]))
            self.assertEqual(root.find(".//iot:commandContainer", ns).text, f"/in-cse/in-name/{cfg['id']}/cmd")


if __name__ == "__main__":
    unittest.main()
