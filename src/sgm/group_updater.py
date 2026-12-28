"""Reconcile a complete desired member list, not incremental guesses."""
from ..group_manager import GroupManager


class GroupUpdater:
    def __init__(self, client, name):
        self.client = client
        self.group = GroupManager(client, name)

    def apply(self, desired):
        wanted = set(desired)
        r = self.client.get(self.group.name)
        if r.rsc == "4004":
            before = set()
            if wanted:
                self.group.create_group(sorted(wanted))
        else:
            before = set(r.require("2000")["m2m:grp"]["mid"])
            if not wanted:
                # Avoid dispatch to stale members when no device qualifies.
                self.group.delete_group()
            elif before != wanted:
                self.group.update_members(sorted(wanted))
        r = self.client.get(self.group.name)
        actual = set() if r.rsc == "4004" else set(r.require("2000")["m2m:grp"]["mid"])
        if actual != wanted:
            raise RuntimeError(f"group does not match selection: expected {wanted}, actual {actual}")
        return {"before": sorted(before), "after": sorted(actual),
                "added": sorted(actual-before), "removed": sorted(before-actual),
                "changed": before != actual}
