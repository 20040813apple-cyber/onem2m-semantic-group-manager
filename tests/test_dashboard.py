import unittest
from src.dashboard import Dashboard
from src.sgm.runtime import DynamicRuntime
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
        self.assertEqual(len(dash.snapshot()["membership"]),2)
        dash.action({"action":"modify","id":"ae_03","field":"floor","value":2})
        r.wait_members(["ae_01","ae_02","ae_03"],5)
        self.assertEqual(len(dash.snapshot()["membership"]),3)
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
