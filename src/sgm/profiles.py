"""RDF description of a device, structured after the TS-0012 Base Ontology.

Device -hasService-> Service -hasOperation-> Operation -exposesCommand-> Command
                                             Operation -hasInput-> OperationInput (name, datatype)
                                             Operation -oneM2MTargetURI-> command container
"""
from dataclasses import dataclass, field
from rdflib import Graph, Literal, Namespace, RDF, URIRef, XSD

IOT = Namespace("urn:iot:")
# Base Ontology namespace. Kept in one place so it can be aligned with the TS-0012 release in use.
M2M = Namespace("https://git.onem2m.org/MAS/BaseOntology/raw/master/base_ontology.owl#")
MAX_RDF = 65536
RDF_FORMATS = {"application/rdf+xml": "xml", "text/turtle": "turtle"}
# Inputs implied by the two simulated command formats when a device config lists none.
FORMAT_INPUTS = {"legacy": {"power": "integer"}}


@dataclass(frozen=True)
class Profile:
    name: str
    member: str                       # default command container, <AE>/cmd
    graph: Graph | None = field(default=None, compare=False, repr=False)
    version: str | None = None        # identifies one published description
    error: str | None = None          # why there is no usable graph
    native: bool | None = None        # described by <semanticDescriptor>; None = no desc resource


def iri(name):
    """Short names live in urn:iot:, anything with a scheme is used as is."""
    return URIRef(name) if ":" in name else IOT[name]


def declared_inputs(config, operation):
    explicit = (config.get("inputs") or {}).get(operation)
    return dict(explicit if explicit is not None else FORMAT_INPUTS.get(config.get("command_format"), {}))


def render_profile(config, member):
    g = Graph()
    g.bind("iot", IOT)
    g.bind("m2m", M2M)
    dev = URIRef("urn:device:" + config["id"])
    if config.get("type") is not None:
        g.add((dev, RDF.type, iri(config["type"])))
    if config.get("floor") is not None:
        g.add((dev, IOT.floor, Literal(config["floor"], datatype=XSD.integer)))
    if config.get("room") is not None:
        g.add((dev, IOT.room, Literal(config["room"])))
    if config.get("place") is not None:
        g.add((dev, IOT.locatedIn, iri(config["place"])))
    g.add((dev, IOT.commandContainer, Literal(member)))
    # A service without operations means "supports nothing"; no service means "not described".
    if config.get("operations") is not None:
        service = URIRef(dev + "#service")
        g.add((dev, M2M.hasService, service))
        g.add((service, RDF.type, M2M.Service))
        for name in config["operations"]:
            op = URIRef(f"{dev}#op_{name}")
            g.add((service, M2M.hasOperation, op))
            g.add((op, RDF.type, M2M.Operation))
            g.add((op, M2M.exposesCommand, iri(name)))
            g.add((iri(name), RDF.type, M2M.Command))
            g.add((op, M2M.oneM2MTargetURI, Literal(member)))
            if config.get("command_format") is not None:
                g.add((op, IOT.commandFormat, Literal(config["command_format"])))
            for key, datatype in declared_inputs(config, name).items():
                node = URIRef(f"{op}_in_{key}")
                g.add((op, M2M.hasInput, node))
                g.add((node, RDF.type, M2M.OperationInput))
                g.add((node, IOT.inputName, Literal(key)))
                g.add((node, M2M.hasDataType, XSD[datatype]))
    return g.serialize(format="xml")


def parse_rdf(rdf, mime="application/rdf+xml"):
    """Parse untrusted RDF; no DOCTYPE (entity expansion) and a bounded size."""
    if mime not in RDF_FORMATS:
        raise ValueError("unsupported RDF format: " + str(mime))
    if not isinstance(rdf, str) or len(rdf) > MAX_RDF or "<!DOCTYPE" in rdf.upper():
        raise ValueError("descriptor too large or unsupported DOCTYPE")
    g = Graph()
    try:
        g.parse(data=rdf, format=RDF_FORMATS[mime])
    except Exception as exc:
        raise ValueError(f"invalid RDF: {exc}") from exc
    return g


def parse_profile(name, member, rdf, mime="application/rdf+xml", version=None):
    g = parse_rdf(rdf, mime)
    own = member.rsplit("/", 1)[0] + "/"
    for predicate in (IOT.commandContainer, M2M.oneM2MTargetURI):
        for target in g.objects(None, predicate):
            # Never let a description point the group at somebody else's resource.
            if not str(target).startswith(own) or ".." in str(target):
                raise ValueError("descriptor command URI does not belong to the registered AE")
    return Profile(name, member, g, version)
