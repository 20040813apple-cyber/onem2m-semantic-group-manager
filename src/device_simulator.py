"""Long-lived simulated AEs; state and command acknowledgements are separate."""
from copy import deepcopy
from .device_ae import DeviceAE
from .om2m_client import content
from .sgm.descriptors import create_descriptor, update_descriptor
from .sgm.profiles import render_profile


class DeviceSimulator:
    def __init__(self, client, callback, native=False):
        self.client, self.callback, self.native = client, callback.rstrip("/"), native
        self.devices = {}
        self.owned = set()
        self.acked = set()
        self.ack_resources = {}

    def add(self, config):
        dev = DeviceAE(self.client, deepcopy(config))
        if dev.name in self.owned or self.client.get(dev.name).rsc != "4004":
            raise ValueError("AE name already exists: " + dev.name)
        dev.register(self.callback + "/cmd/" + dev.name)
        self.owned.add(dev.name)
        self.devices[dev.name] = dev
        dev.create_resources()
        dev.subscribe_cmd(self.callback + "/cmd")
        create_descriptor(self.client, dev.name, render_profile(config, dev.member), self.native)
        return dev

    def modify(self, name, patch):
        """Change the device and publish the matching description."""
        self._check(patch)
        dev = self.devices[name]
        config = {**dev.config, **deepcopy(patch)}
        update_descriptor(self.client, name, render_profile(config, dev.member), self.native)
        dev.config = config

    def drift(self, name, patch):
        """Change what the device really does while its published description stays stale."""
        self._check(patch)
        self.devices[name].config.update(deepcopy(patch))

    @staticmethod
    def _check(patch):
        if {"id", "command_container"} & set(patch):
            raise ValueError("use remove/add to change id or command container")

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
