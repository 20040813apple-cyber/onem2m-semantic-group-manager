"""Stage 2: does the candidate declare the operation with a matching command format?"""
from .profiles import IOT, M2M, iri
from .tasks import operations, value_matches

OPERATIONS = f"""PREFIX m2m: <{M2M}>
PREFIX iot: <{IOT}>
SELECT ?op ?format ?target WHERE {{
  ?device m2m:hasService/m2m:hasOperation ?op .
  ?op m2m:exposesCommand ?command .
  OPTIONAL {{ ?op iot:commandFormat ?format }}
  OPTIONAL {{ ?op m2m:oneM2MTargetURI ?target }}
}} ORDER BY ?op"""
INPUTS = f"""PREFIX m2m: <{M2M}>
PREFIX iot: <{IOT}>
SELECT ?input ?name ?type WHERE {{
  ?op m2m:hasInput ?input .
  OPTIONAL {{ ?input iot:inputName ?name }}
  OPTIONAL {{ ?input m2m:hasDataType ?type }}
}}"""


class CompatibilityChecker:
    def check(self, profile, device, task):
        """Return ("eligible", container URI) or ("rejected"/"pending", reason)."""
        if (device, M2M.hasService, None) not in profile.graph:
            return "pending", "missing_operations"
        # Every command of the task goes to the same group, so a member must accept all of them.
        verdicts = [self._command(profile, device, name, task["command_template"]) for name in operations(task)]
        for wanted in ("rejected", "pending"):
            for verdict in verdicts:
                if verdict[0] == wanted:
                    return verdict
        if len({target for _, target in verdicts}) > 1:
            return "rejected", "command_container_mismatch"     # one member URI cannot serve both
        return verdicts[0]

    def _command(self, profile, device, name, template):
        g = profile.graph
        rows = list(g.query(OPERATIONS, initBindings={"device": device, "command": iri(name)}))
        if not rows:
            return "rejected", "unsupported_operation"
        verdicts = [self._operation(g, row, profile, template) for row in rows]
        # One suitable way to issue the command is enough; otherwise prefer "pending" over "rejected".
        for wanted in ("eligible", "pending", "rejected"):
            for verdict in verdicts:
                if verdict[0] == wanted:
                    return verdict

    @staticmethod
    def _operation(g, row, profile, template):
        if row.format is None:
            return "pending", "missing_command_format"
        if str(row.format) != template["format"]:
            return "rejected", "command_format_mismatch"
        inputs = {}
        for item in g.query(INPUTS, initBindings={"op": row.op}):
            if item.name is None or item.type is None:
                return "pending", "incomplete_input_description"
            inputs[str(item.name)] = str(item.type)
        values = template["parameters"]
        if set(inputs) != set(values):
            return "rejected", "input_name_mismatch"
        if not all(value_matches(values[k], inputs[k]) for k in inputs):
            return "rejected", "input_type_mismatch"
        return "eligible", str(row.target) if row.target is not None else profile.member
