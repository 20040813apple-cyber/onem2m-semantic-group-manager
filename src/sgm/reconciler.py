"""Discover live session AEs, read RDF descriptors, then apply selection."""
import time
from dataclasses import asdict
from .profiles import Profile, parse_profile
from ..om2m_client import content


class Reconciler:
    def __init__(self, client, prefix, task, selector, updater):
        self.client, self.prefix, self.task = client, prefix, task
        self.selector, self.updater = selector, updater

    def scan(self):
        result = self.client.get("?fu=1&ty=2").require("2000")
        profiles = []
        for uri in result["m2m:uril"]:
            name = uri.rstrip("/").rsplit("/", 1)[-1]
            if not name.startswith(self.prefix):
                continue
            member = self.client.member(name + "/cmd")
            r = self.client.latest(name + "/desc")
            if r.rsc == "4004":
                profiles.append(Profile(name,None,None,None,None,None,member))
                continue
            data = r.require("2000")
            try:
                doc = content(data)
                if doc.get("format") != "application/rdf+xml":
                    raise ValueError("unknown profile format")
                profile = parse_profile(name, member, doc["rdf"])
            except (ValueError, TypeError, KeyError, AttributeError, SyntaxError):
                profile = Profile(name,None,None,None,None,None,member)
            # A profile without a working command target must not become a member.
            target = self.client.get(name + "/cmd")
            if target.rsc == "4004":
                profile = Profile(name,None,None,None,None,None,member)
            else:
                target.require("2000")
            profiles.append(profile)
        return profiles

    def reconcile(self, reason):
        start = time.monotonic()
        profiles = self.scan()
        decision = self.selector.select(profiles, self.task)
        # Fail closed if an adapter returns a member outside the discovered session.
        allowable = {p.member for p in profiles}
        if not set(decision.eligible) <= allowable:
            raise ValueError("selector returned unknown member")
        result = self.updater.apply(decision.eligible)
        return {"reason": reason, "selection": asdict(decision), **result,
                "reconcile_ms": round((time.monotonic()-start)*1000, 2)}
