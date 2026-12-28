"""RDF/XML transport for OM2M 1.4.1 fallback descriptors."""
from dataclasses import dataclass
from xml.etree import ElementTree as ET

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
IOT = "urn:iot:"
ET.register_namespace("rdf", RDF)
ET.register_namespace("iot", IOT)


@dataclass(frozen=True)
class Profile:
    name: str
    kind: str | None
    floor: int | None
    room: str | None
    operations: tuple[str, ...] | None
    command_format: str | None
    member: str
    rdf: str = ""


def render_profile(config, member):
    root = ET.Element(f"{{{RDF}}}RDF")
    desc = ET.SubElement(root, f"{{{RDF}}}Description", {f"{{{RDF}}}about": "urn:device:" + config["id"]})
    if config.get("type") is not None:
        ET.SubElement(desc, f"{{{RDF}}}type", {f"{{{RDF}}}resource": IOT + config["type"]})
    for key, tag in (("floor","floor"),("room","room"),("command_format","commandFormat")):
        if config.get(key) is not None:
            ET.SubElement(desc, f"{{{IOT}}}{tag}").text = str(config[key])
    if config.get("operations") is not None:
        ET.SubElement(desc, f"{{{IOT}}}operationsDeclared").text = "true"
        for op in config["operations"]:
            ET.SubElement(desc, f"{{{IOT}}}operation", {f"{{{RDF}}}resource": IOT + op})
    ET.SubElement(desc, f"{{{IOT}}}commandContainer").text = member
    return ET.tostring(root, encoding="unicode")


def parse_profile(name, member, rdf):
    # Local course simulation only; bound the XML payload and do not trust an arbitrary command URI.
    if len(rdf) > 65536 or "<!DOCTYPE" in rdf.upper():
        raise ValueError("descriptor too large or unsupported DOCTYPE")
    root = ET.fromstring(rdf)
    desc = root.find(f"{{{RDF}}}Description")
    if desc is None:
        raise ValueError("missing RDF Description")
    def text(tag):
        return desc.findtext(f"{{{IOT}}}{tag}")
    def term(node):
        value = node.get(f"{{{RDF}}}resource", "")
        return value[len(IOT):] if value.startswith(IOT) else None
    kind_node = desc.find(f"{{{RDF}}}type")
    ops = [term(n) for n in desc.findall(f"{{{IOT}}}operation")]
    if text("commandContainer") != member:
        raise ValueError("descriptor command URI does not match registered AE")
    if any(op is None for op in ops):
        raise ValueError("unsupported operation URI")
    return Profile(name, term(kind_node) if kind_node is not None else None,
                   int(text("floor")) if text("floor") is not None else None,
                   text("room"), tuple(ops) if ops or text("operationsDeclared") == "true" else None,
                   text("commandFormat"), member, rdf)
