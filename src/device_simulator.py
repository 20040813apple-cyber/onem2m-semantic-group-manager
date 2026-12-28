"""Long-lived simulated AEs; state and command acknowledgements are separate."""
from copy import deepcopy
from .device_ae import DeviceAE
from .om2m_client import CNT, CIN, SUB, cin, content
from .sgm.profiles import render_profile, parse_profile


class DeviceSimulator:
    def __init__(self, client, callback):
        self.client, self.callback = client, callback.rstrip("/")
        self.devices = {}
        self.owned = set()
        self.acked = set()
        self.ack_resources = {}

    def add(self, config):
        dev = DeviceAE(self.client, deepcopy(config))
        if dev.name in self.owned or self.client.get(dev.name).rsc != "4004":
            raise ValueError("AE name already exists: " + dev.name)
        dev.register()
        self.owned.add(dev.name)
        self.devices[dev.name] = dev
        dev.create_resources()
        self.client.create(dev.name, CNT, {"m2m:cnt":{"rn":"desc","lbl":["rdf-fallback"]}}).require("2001")
        self.write_profile(dev.name, config)
        dev.subscribe_cmd(self.callback + "/cmd")
        self.watch_descriptor(dev.name)
        return dev

    def write_profile(self, name, config):
        dev = self.devices[name]
        if config["id"] != name:
            raise ValueError("AE id cannot change")
        doc = render_profile(config, dev.member)
        self.client.create(name + "/desc", CIN, cin({"format":"application/rdf+xml","rdf":doc})).require("2001")
        dev.config = deepcopy(config)

    def modify(self, name, patch):
        if "id" in patch:
            raise ValueError("use remove/add to change id")
        self.write_profile(name, {**self.devices[name].config, **patch})

    def watch_descriptor(self, name):
        r = self.client.create(name + "/desc", SUB, {"m2m:sub":{
            "rn":"sub_w2_desc","nu":[self.callback + "/desc/" + name],"nct":1,"enc":{"net":[3]}}})
        # An unsupported notification is recoverable via periodic discovery.
        return r.rsc == "2001"

    def remove(self, name):
        if name not in self.owned:
            raise ValueError("not a session-owned AE")
        self.client.remove_if_present(name)
        self.owned.remove(name)
        self.devices.pop(name, None)
        self.acked = {key for key in self.acked if key[0] != name}
        self.ack_resources = {key: path for key, path in self.ack_resources.items() if key[0] != name}

    def handle_command(self, name, rep):
        if name not in self.devices:
            return None
        dev = self.devices[name]
        cmd = content(rep)
        if not isinstance(cmd, dict) or not isinstance(cmd.get("command_id"), str) or not cmd["command_id"]:
            return None
        key = (name, cmd["command_id"])
        if key in self.acked:
            return None
        if cmd["command_id"] in dev.processed:
            ack = dev.processed[cmd["command_id"]]
        else:
            # Check the currently published capability, including external descriptor edits.
            r = self.client.latest(name + "/desc")
            doc = content(r.require("2000"))
            profile = parse_profile(name, dev.member, doc["rdf"])
            dev.config["operations"] = list(profile.operations or ())
            if profile.command_format != "empty-json":
                ack = {"command_id":cmd["command_id"],"ae_id":name,"status":"failed",
                       "state":dev.state,"reason":"command_format_mismatch"}
                dev.processed[cmd["command_id"]] = ack
            else:
                ack = dev.execute_command(cmd)
        # OM2M may resolve /la ambiguously when CINs have the same creation second.
        # Verify the exact resource returned by CREATE instead of the latest alias.
        if key not in self.ack_resources:
            created = dev.send_ack(ack)["m2m:cin"]
            rn = created.get("rn")
            if not isinstance(rn, str) or not rn or "/" in rn:
                raise RuntimeError(f"Invalid created ACK resource name for {key}")
            self.ack_resources[key] = name + "/ack/" + rn
        path = self.ack_resources[key]
        stored = content(self.client.get(path).require("2000"))
        if stored != ack:
            raise RuntimeError(f"ACK stored content mismatch: {path}, expected command_id={cmd['command_id']}, actual={stored}")
        self.acked.add(key)
        return ack
