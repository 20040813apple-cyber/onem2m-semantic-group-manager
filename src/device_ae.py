import base64
from pathlib import Path
from .om2m_client import AE, CNT, CIN, SUB, SMD, cin


class DeviceAE:
    def __init__(self, client, config):
        self.client, self.config = client, config
        self.name = config['id']
        self.state = 'ON'
        self.processed = {}

    @property
    def member(self):
        return self.client.member(self.name + '/cmd')

    def register(self):
        self.client.create('', AE, {'m2m:ae': {'rn': self.name,
            'api': 'N.week1.lamp', 'rr': False}}).require('2001')

    def create_resources(self):
        for child in ('cmd', 'ack'):
            self.client.create(self.name, CNT, {'m2m:cnt': {'rn': child}}).require('2001')

    def describe(self, rdf_path, native=False):
        """Use a native SMD only after the platform probe confirms support."""
        rdf = Path(rdf_path).read_text(encoding='utf-8')
        if native:
            r = self.client.create(self.name, SMD, {'m2m:smd': {'rn': 'desc',
                'dcrp': 'application/rdf+xml:1', 'dsp': base64.b64encode(rdf.encode()).decode()}})
            r.require('2001')
            return 'native-smd'
        self.client.create(self.name, CNT, {'m2m:cnt': {'rn': 'desc', 'lbl': ['rdf-fallback']}}).require('2001')
        self.client.create(self.name + '/desc', CIN, cin({'format': 'application/rdf+xml', 'rdf': rdf})).require('2001')
        return 'container-fallback'

    def subscribe_cmd(self, callback_base):
        return self.client.create(self.name + '/cmd', SUB, {'m2m:sub': {
            'rn': 'sub_cmd', 'nu': [callback_base.rstrip('/') + '/' + self.name],
            'nct': 1, 'enc': {'net': [3]}}}).require('2001')

    def execute_command(self, cmd):
        if not isinstance(cmd, dict) or not isinstance(cmd.get('command_id'), str) or not cmd['command_id']:
            raise ValueError('command_id required')
        key = cmd['command_id']
        if key in self.processed:
            return self.processed[key]
        op = cmd.get('operation')
        reason = None
        if op not in self.config['operations']:
            reason = 'unsupported_operation'
        elif cmd.get('parameters') != {}:
            reason = 'invalid_parameters'
        elif op == 'turnOff':
            self.state = 'OFF'
        elif op == 'turnOn':
            self.state = 'ON'
        else:
            reason = 'not_implemented'
        ack = {'command_id': key, 'ae_id': self.name, 'status': 'failed' if reason else 'success',
               'state': self.state, 'reason': reason}
        self.processed[key] = ack
        return ack

    def send_ack(self, ack):
        return self.client.create(self.name + '/ack', CIN, cin(ack)).require('2001')

    def unregister(self):
        self.client.remove_if_present(self.name)
