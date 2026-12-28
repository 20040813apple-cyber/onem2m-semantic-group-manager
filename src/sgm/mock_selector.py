"""Replaceable baseline; NOT SPARQL or the final semantic inference implementation."""
from dataclasses import dataclass


@dataclass
class Selection:
    eligible: list[str]
    rejected: dict[str, str]
    pending: dict[str, str]


class MockSelector:
    def select(self, profiles, task):
        result = Selection([], {}, {})
        for p in profiles:
            if any(v is None for v in (p.kind, p.floor, p.room, p.operations, p.command_format)):
                result.pending[p.name] = "missing_profile_fields"
            elif p.kind not in task["target_types"] or p.floor != task["floor"] or p.room != task["room"]:
                result.rejected[p.name] = "semantic_mismatch"
            elif task["operation"] not in p.operations:
                result.rejected[p.name] = "unsupported_operation"
            elif p.command_format != task["command_format"]:
                result.rejected[p.name] = "command_format_mismatch"
            else:
                result.eligible.append(p.member)
        result.eligible.sort()
        return result
