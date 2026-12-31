"""Grouping methods behind one interface: select(profiles, task) -> Selection."""
from dataclasses import dataclass, field
from .compatibility import CompatibilityChecker
from .profiles import IOT
from .semantic_matcher import SemanticMatcher


@dataclass
class Selection:
    eligible: list[str] = field(default_factory=list)       # command container URIs
    rejected: dict[str, str] = field(default_factory=dict)  # AE name -> reason
    pending: dict[str, str] = field(default_factory=dict)   # AE name -> missing information
    candidates: list[str] = field(default_factory=list)     # AE names that passed stage 1


class SemanticSelector:
    """Proposed method: SPARQL candidates, then operation/command compatibility."""
    label = "SPARQL 語義比對 + 操作相容性檢查"
    uses_feedback = True      # failed ACKs suspend a member until its description changes

    def __init__(self, matcher=None, checker=None):
        self.matcher = matcher or SemanticMatcher()
        self.checker = checker or CompatibilityChecker()

    def select(self, profiles, task):
        found, rejected, pending = self.matcher.match(profiles, task)
        result = Selection(rejected=rejected, pending=pending, candidates=sorted(found))
        for p in profiles:
            if p.name in found:
                verdict, detail = self.evaluate(p, found[p.name], task)
                if verdict == "eligible":
                    result.eligible.append(detail)
                else:
                    getattr(result, verdict)[p.name] = detail
        result.eligible.sort()
        return result

    def evaluate(self, profile, device, task):
        return self.checker.check(profile, device, task)


class SemanticOnlySelector(SemanticSelector):
    """Baseline: every stage 1 candidate joins, whatever commands it accepts."""
    label = "僅依語義條件分組（比較基準）"
    uses_feedback = False

    def evaluate(self, profile, device, task):
        target = profile.graph.value(device, IOT.commandContainer)
        return "eligible", str(target) if target is not None else profile.member
