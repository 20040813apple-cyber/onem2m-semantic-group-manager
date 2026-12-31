"""Task definition: target class, location scope, operation and command template."""
import re

XSD = "http://www.w3.org/2001/XMLSchema#"
_INTEGER = {"integer", "int", "long", "short", "byte", "nonNegativeInteger", "positiveInteger",
            "unsignedInt", "unsignedLong", "unsignedShort", "unsignedByte"}
_DECIMAL = {"decimal", "double", "float"}


def value_matches(value, datatype):
    """True if a JSON value can be sent to an input declared with this XSD datatype."""
    if not datatype.startswith(XSD):
        return False
    short = datatype[len(XSD):]
    if isinstance(value, bool):
        return short == "boolean"
    if isinstance(value, int):
        return short in _INTEGER | _DECIMAL
    if isinstance(value, float):
        return short in _DECIMAL
    return isinstance(value, str) and short == "string"


def operations(task):
    """Commands sent through the task's one group: "operations" (list) or a single "operation"."""
    return list(task["operations"]) if "operations" in task else [task["operation"]]


def validate_task(task):
    """Raise ValueError unless the task can be evaluated; return it unchanged."""
    if not isinstance(task, dict):
        raise ValueError("task must be a JSON object")
    if not isinstance(task.get("id"), str) or not re.fullmatch(r"[A-Za-z0-9_]{1,40}", task["id"]):
        raise ValueError("task id must be 1-40 letters, digits or underscores")
    if ("operation" in task) == ("operations" in task):
        raise ValueError("task needs either operation or operations")
    names = task["operations"] if "operations" in task else [task["operation"]]
    if not isinstance(names, list) or not names or len(names) != len(set(map(str, names))):
        raise ValueError("task operations must be a non-empty list without duplicates")
    for key, name in [("target_class", task.get("target_class"))] + [("operation", n) for n in names]:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.:/#-]+", name):
            raise ValueError(f"task {key} must be a class/command name or IRI")
    scope = task.get("location")
    if not isinstance(scope, dict) or not scope or set(scope) - {"floor", "room"}:
        raise ValueError("task location needs floor and/or room")
    if "floor" in scope and type(scope["floor"]) is not int:
        raise ValueError("task floor must be an integer")
    if "room" in scope and not isinstance(scope["room"], str):
        raise ValueError("task room must be a string")
    template = task.get("command_template")
    if not isinstance(template, dict) or not isinstance(template.get("format"), str) \
            or not isinstance(template.get("parameters"), dict):
        raise ValueError("task command_template needs format and parameters")
    if any(not isinstance(v, (bool, int, float, str)) for v in template["parameters"].values()):
        raise ValueError("command parameters must be simple values")
    return task


def build_command(task, command_id, operation=None):
    allowed = operations(task)
    operation = operation or allowed[0]
    if operation not in allowed:
        raise ValueError(f"operation {operation} is not part of task {task['id']}")
    return {"command_id": command_id, "operation": operation,
            "parameters": dict(task["command_template"]["parameters"])}
