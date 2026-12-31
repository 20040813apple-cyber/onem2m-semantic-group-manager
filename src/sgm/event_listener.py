"""Subscriptions that tell the SGM about AE, description, ACK and task changes.

Every subscription is best effort: whatever the CSE refuses is covered by periodic discovery.
"""
from ..om2m_client import SUB


class EventListener:
    def __init__(self, client, callback, root_name="sub_sgm_newae", name="sub_sgm"):
        self.client, self.callback = client, callback.rstrip("/")
        self.root_name, self.name = root_name, name
        self.seen = set()          # subscriptions (re)created by this process
        self.event_types = []

    def _subscribe(self, parent, name, route, choices):
        path = f"{parent}/{name}".lstrip("/")
        if path not in self.seen:
            # A leftover from an earlier run may point at a dead callback.
            self.client.remove_if_present(path)
        elif self.client.get(path).rsc == "2000":
            return None
        for events in choices:
            r = self.client.create(parent, SUB, {"m2m:sub": {
                "rn": name, "nu": [f"{self.callback}/{route}"], "nct": 1, "enc": {"net": events}}})
            if r.rsc == "2001":
                self.seen.add(path)
                return events
        return []

    def subscribe(self):
        """CSEBase: 3 = direct child created (new AE), 4 = direct child deleted."""
        self.event_types = self._subscribe("", self.root_name, "root", ([3, 4], [3])) or []
        return self.event_types

    def watch(self, ae, native):
        """AE: desc created/deleted and AE deleted; desc: updated; ack: execution results."""
        self._subscribe(ae, self.name, "ae/" + ae, ([2, 3, 4], [3, 4], [3]))
        if native is not None:
            self._subscribe(ae + "/desc", self.name, "desc/" + ae, ([1],) if native else ([3],))
        self._subscribe(ae + "/ack", self.name, "ack/" + ae, ([3],))

    def watch_tasks(self, path):
        self._subscribe(path, self.name, "task", ([3, 4], [3]))

    def forget(self, ae):
        self.seen = {p for p in self.seen if not p.startswith(ae + "/")}

    def unregister(self):
        """Remove what this process subscribed to, outside resources it deletes anyway."""
        for path in sorted(self.seen):
            self.client.remove_if_present(path)
        self.seen.clear()

    @staticmethod
    def classify(path):
        parts = path.rstrip("/").split("/")
        if parts[-1] in ("root", "task"):
            return parts[-1], None
        if len(parts) >= 2 and parts[-2] in ("cmd", "desc", "ack", "ae"):
            return parts[-2], parts[-1]
        return "unknown", None
