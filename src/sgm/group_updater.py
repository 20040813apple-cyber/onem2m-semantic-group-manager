"""Reconcile a complete desired member list, not incremental guesses."""
from ..group_manager import GroupManager


class GroupUpdater:
    def __init__(self, client, name, label=None):
        self.client = client
        self.group = GroupManager(client, name, label)
        self.applied = set() # last list written here; the CSE may drop deleted members by itself
        self.uris = {}       # resource ID -> structured URI, for CSEs that normalize memberIDs

    def learn(self, uris):
        for uri in uris:
            if uri not in self.uris.values():
                r = self.client.get(uri.removeprefix(self.client.member("")))
                ri = r.data["m2m:cnt"].get("ri") if r.rsc == "2000" else None
                if ri:
                    self.uris[ri.rsplit("/", 1)[-1]] = uri

    def members(self):
        r = self.client.get(self.group.name)
        if r.rsc == "4004":
            return None
        grp = r.require("2000")["m2m:grp"]
        if grp.get("mtv") is False:
            raise RuntimeError("group member types are not validated (memberTypeValidated=false)")
        own = self.client.member("")
        return {m if m.startswith(own) else self.uris.get(m.rsplit("/", 1)[-1], m) for m in grp.get("mid") or []}

    def apply(self, desired):
        wanted = set(desired)
        self.learn(wanted)
        current = self.members()
        before = (current or set()) | self.applied
        if current is None:
            if wanted:
                self.group.create_group(sorted(wanted))
        elif not wanted:
            # Avoid dispatch to stale members when no device qualifies.
            self.group.delete_group()
        elif current != wanted:
            self.group.update_members(sorted(wanted))
        actual = self.members() or set()
        if actual != wanted:
            raise RuntimeError(f"group does not match selection: expected {wanted}, actual {actual}")
        self.applied = actual
        return {"before": sorted(before), "after": sorted(actual),
                "added": sorted(actual-before), "removed": sorted(before-actual),
                "changed": before != actual}
