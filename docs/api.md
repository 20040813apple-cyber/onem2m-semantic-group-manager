# Module interface (draft)
- OM2MClient: base URL configured via OM2M_BASE; methods create/get/update/delete/latest/member.
- GroupManager(client, name): create_group(members), get_group(), update_members(members), send_command(command), delete_group().
- Members use CSE-relative structured IDs, e.g. /in-cse/in-name/ae_01/cmd. Group response may normalize IDs.
- Device config: id, type, floor, room, operations. IDs are identifiers only, not selection criteria.
- Command: {"command_id":"unique-id","operation":"turnOff","parameters":{}}
- ACK: {"command_id":"unique-id","ae_id":"ae_01","status":"success","state":"OFF","reason":null}
- Semantic profiles: RDF/XML in semantics/devices. A fallback desc container holds a JSON CIN with format and rdf; native SMD is a different resource type. SGM should distinguish them and parse the RDF either way.
- The starter ontology is provisional; teammate must align it with the final Base Ontology and task schema.
- Update_members receives the full desired member list, not just the delta.
