"""Session event routing. CSEBase creation/deletion support is probed at runtime."""
from ..om2m_client import SUB
from ..notification_server import notification_content


class EventListener:
    def __init__(self, client, callback, subscription):
        self.client, self.callback, self.subscription = client, callback.rstrip("/"), subscription
        self.created = False
        self.event_types = []

    def subscribe(self):
        for events in ([3,4], [3]):
            r = self.client.create("", SUB, {"m2m:sub":{
                "rn":self.subscription,"nu":[self.callback + "/root"],"nct":1,"enc":{"net":events}}})
            if r.rsc == "2001":
                self.created, self.event_types = True, events
                return events
        return []

    def unregister(self):
        if self.created:
            self.client.remove_if_present(self.subscription)
            self.created = False

    @staticmethod
    def classify(path):
        parts = path.rstrip("/").split("/")
        if parts[-1] == "root":
            return "root", None
        if len(parts) >= 2 and parts[-2] in ("cmd", "desc"):
            return parts[-2], parts[-1]
        return "unknown", None
