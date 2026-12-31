"""Discover live AEs, read their descriptions, then apply the selection per task."""
import time
from dataclasses import asdict
from .descriptors import read_profile
from .tasks import operations


class Reconciler:
    def __init__(self, client, prefix, selector, excluded=()):
        self.client, self.prefix, self.selector = client, prefix, selector
        self.excluded = set(excluded)
        # (AE, operation) -> (failure reason, description version it happened under)
        self.quarantine = {}

    def discover(self):
        """AE names in scope. The prefix only isolates test sessions; it is empty in production."""
        result = self.client.get("?fu=1&ty=2").require("2000")
        names = {uri.rstrip("/").rsplit("/", 1)[-1] for uri in result["m2m:uril"] or []}
        return sorted(n for n in names if n.startswith(self.prefix) and n not in self.excluded)

    def scan(self):
        # AEs rather than descriptors are enumerated, because undescribed AEs must end up pending.
        return [read_profile(self.client, name) for name in self.discover()]

    def select(self, profiles, task):
        decision = self.selector.select(profiles, task)
        by_name = {p.name: p for p in profiles}
        owner = {}
        for uri in decision.eligible:
            relative = uri.removeprefix(self.client.member("")).split("/", 1)
            # Fail closed if an adapter returns a member outside the discovered AEs.
            if len(relative) != 2 or relative[0] not in by_name:
                raise ValueError("selector returned unknown member")
            owner[uri] = relative
        for uri, (name, path) in owner.items():
            reason = next(filter(None, (self._blocked(by_name[name], op) for op in operations(task))), None)
            if reason is None:
                # A profile without a working command target must not become a member.
                target = self.client.get(f"{name}/{path}")
                if target.rsc == "4004" or "m2m:cnt" not in target.require("2000"):
                    reason = "missing_command_container"
            if reason:
                decision.eligible.remove(uri)
                decision.pending[name] = reason
        return decision

    def _blocked(self, profile, operation):
        key = (profile.name, operation)
        if key not in self.quarantine:
            return None
        reason, version = self.quarantine[key]
        if version != profile.version:
            del self.quarantine[key]      # described anew: judge it again
            return None
        return "execution_failed:" + reason

    def reconcile(self, reason, profiles, task, updater):
        start = time.monotonic()
        decision = self.select(profiles, task)
        result = updater.apply(decision.eligible)
        return {"task": task["id"], "reason": reason, "selection": asdict(decision), **result,
                "reconcile_ms": round((time.monotonic()-start)*1000, 2)}
