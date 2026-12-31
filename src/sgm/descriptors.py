"""Read/write device descriptions: native <semanticDescriptor> or container fallback."""
import base64
from dataclasses import replace
from .profiles import Profile, parse_profile
from ..om2m_client import CNT, CIN, SMD, cin, content

RDF_XML = "application/rdf+xml"
# OM2M orders contentInstances by a creationTime with one-second resolution, so /la is ambiguous
# after two writes in one second. Keeping a single instance makes it exact.
ONLY_LATEST = {"mni": 1}
# m2m:semanticFormat (TS-0004): 4 = RDF/XML, 5 = Turtle
SMD_FORMATS = {4: RDF_XML, 5: "text/turtle"}

PROBE_RDF = (b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="urn:sgm:probe">'
             b'<rdf:type rdf:resource="urn:sgm:Probe"/></rdf:Description></rdf:RDF>')


def native_supported(client, parent):
    """Probe ty=24 once below an AE we own; OM2M 1.4.1 answers 5001 (not implemented)."""
    probe = "smd_probe"
    body = {"m2m:smd": {"rn": probe, "dcrp": 4,
                        "dsp": base64.b64encode(PROBE_RDF).decode()}}
    try:
        ok = client.create(parent, SMD, body).rsc == "2001"
    except RuntimeError:
        return False
    if ok:
        client.remove_if_present(f"{parent}/{probe}")
    return ok


def _smd(rdf):
    return {"dcrp": 4, "dsp": base64.b64encode(rdf.encode()).decode()}


def create_descriptor(client, ae, rdf, native):
    if native:
        client.create(ae, SMD, {"m2m:smd": {"rn": "desc", **_smd(rdf)}}).require("2001")
    else:
        client.create(ae, CNT, {"m2m:cnt": {"rn": "desc", "lbl": ["rdf-fallback"], **ONLY_LATEST}}).require("2001")
        update_descriptor(client, ae, rdf, native)


def update_descriptor(client, ae, rdf, native):
    if native:
        client.update(ae + "/desc", {"m2m:smd": _smd(rdf)}).require("2004")
    else:
        client.create(ae + "/desc", CIN, cin({"format": RDF_XML, "rdf": rdf})).require("2001")


def read_profile(client, ae):
    """Whichever form the AE used: <semanticDescriptor> or container with contentInstances."""
    member = client.member(ae + "/cmd")
    r = client.get(ae + "/desc")
    if r.rsc == "4004":
        return Profile(ae, member, error="missing_descriptor")
    native = "m2m:smd" in r.require("2000")
    if not native:
        latest = client.latest(ae + "/desc")
        if latest.rsc == "4004":
            return Profile(ae, member, error="empty_descriptor", native=False)
        latest.require("2000")
    try:
        if native:
            smd = r.data["m2m:smd"]
            rdf = base64.b64decode(smd["dsp"], validate=True).decode()
            profile = parse_profile(ae, member, rdf, SMD_FORMATS.get(int(smd["dcrp"])), f"{smd.get('lt')}/{hash(rdf)}")
        else:
            doc, item = content(latest.data), latest.data["m2m:cin"]
            profile = parse_profile(ae, member, doc["rdf"], doc["format"], item.get("ri") or item.get("rn"))
        return replace(profile, native=native)
    except (ValueError, TypeError, KeyError, AttributeError):
        return Profile(ae, member, error="invalid_descriptor", native=native)
