"""Stage 1: SPARQL selection of AEs whose class and location fit the task."""
from pathlib import Path
from rdflib import Dataset, Graph, Literal, RDF, RDFS, URIRef
from .profiles import IOT, iri

ONTOLOGY = Path(__file__).resolve().parents[2] / "semantics"      # every *.ttl in it
PREFIXES = f"""PREFIX rdf: <{RDF}>
PREFIX rdfs: <{RDFS}>
PREFIX iot: <{IOT}>
"""
# Device facts are read from its own named graph, class/place knowledge only from the
# ontology (default graph), so a device cannot redefine the class hierarchy.
LOCATION = """
  {{ GRAPH ?g {{ ?device iot:{key} ?{key} }} }}
  UNION
  {{ GRAPH ?g {{ ?device iot:locatedIn ?place_{key} }} ?place_{key} iot:locatedIn*/iot:{key} ?{key} }}
"""


def candidate_query(task):
    where = f"""
  GRAPH ?g {{ ?device rdf:type ?class }}
  ?class rdfs:subClassOf* {iri(task['target_class']).n3()} ."""
    for key, value in task["location"].items():
        where += LOCATION.format(key=key)
        where += f"  FILTER(STR(?{key}) = {Literal(str(value)).n3()})\n"
    return PREFIXES + "SELECT DISTINCT ?g ?device WHERE {" + where + "}"


class SemanticMatcher:
    def __init__(self, ontology=ONTOLOGY):
        if isinstance(ontology, Graph):
            self.ontology = ontology
        else:
            self.ontology = Graph()
            for path in sorted(Path(ontology).glob("*.ttl")):
                self.ontology.parse(path, format="turtle")

    def dataset(self, profiles):
        ds = Dataset()
        for triple in self.ontology:
            ds.add(triple)
        names = {}
        for i, p in enumerate(profiles):
            gid = URIRef(f"urn:sgm:ae:{i}")
            names[gid] = p.name
            graph = ds.graph(gid)
            for triple in p.graph:
                graph.add(triple)
        return ds, names

    def match(self, profiles, task):
        """Return ({name: device node}, {name: rejection}, {name: missing information})."""
        rejected, pending = {}, {}
        usable = []
        for p in profiles:
            if p.graph is None:
                pending[p.name] = p.error or "missing_descriptor"
            else:
                usable.append(p)
        ds, names = self.dataset(usable)
        candidates = {}
        for row in ds.query(candidate_query(task)):
            candidates.setdefault(names[row.g], row.device)
        for p in usable:
            if p.name not in candidates:
                verdict, reason = self.explain(p, task)
                (rejected if verdict == "rejected" else pending)[p.name] = reason
        return candidates, rejected, pending

    def explain(self, profile, task):
        """A definite mismatch rejects; otherwise the missing fact makes it pending."""
        target = iri(task["target_class"])
        # Nodes describing services/operations also have types; only the device has a command container.
        devices = set(profile.graph.subjects(IOT.commandContainer)) or set(profile.graph.subjects(RDF.type))
        types = {t for d in devices for t in profile.graph.objects(d, RDF.type)}
        matching = [t for t in types if target in self.ontology.transitive_objects(t, RDFS.subClassOf)]
        if types and not matching:
            known = any((t, None, None) in self.ontology for t in types)
            if known:
                return "rejected", "type_mismatch"
        missing = None if matching else ("unknown_class" if types else "missing_type")
        for key, wanted in task["location"].items():
            values = {str(v) for d in devices for v in profile.graph.objects(d, IOT[key])}
            for d in devices:
                for place in profile.graph.objects(d, IOT.locatedIn):
                    for above in self.ontology.transitive_objects(place, IOT.locatedIn):
                        values |= {str(v) for v in self.ontology.objects(above, IOT[key])}
            if not values:
                missing = missing or "missing_location"
            elif str(wanted) not in values:
                return "rejected", "location_mismatch"
        return "pending", missing or "undetermined"
