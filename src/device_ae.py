import base64
from pathlib import Path
from .om2m_client import AE, CNT, CIN, SUB, SMD, cin
from .sgm.profiles import declared_inputs
from .sgm.tasks import XSD, value_matches


class DeviceAE:
    def __init__(self, client, config):
        self.client, self.config = client, config
        self.name = config['id']
        self.state = 'ON'
        self.level = None
        self.cmd = self.name + '/' + config.get('command_container', 'cmd')
        self.processed = {}

    @property
    def member(self):
        return self.client.member(self.cmd)

    def register(self, point_of_access=None):
        ae = {'rn': self.name, 'api': 'N.week1.lamp', 'rr': bool(point_of_access)}
        if point_of_access:
            ae['poa'] = [point_of_access]
        self.client.create('', AE, {'m2m:ae': ae}).require('2001')

    def create_resources(self):
        for child in (self.cmd.rsplit('/', 1)[-1], 'ack'):
            self.client.create(self.name, CNT, {'m2m:cnt': {'rn': child}}).require('2001')

    def describe(self, rdf_path, native=False):
        """Use a native SMD only after the platform probe confirms support."""
        rdf = Path(rdf_path).read_text(encoding='utf-8')
        if native:
            r = self.client.create(self.name, SMD, {'m2m:smd': {'rn': 'desc',
                'dcrp': 4, 'dsp': base64.b64encode(rdf.encode()).decode()}})
            r.require('2001')
            return 'native-smd'
        self.client.create(self.name, CNT, {'m2m:cnt': {'rn': 'desc', 'lbl': ['rdf-fallback']}}).require('2001')
        self.client.create(self.name + '/desc', CIN, cin({'format': 'application/rdf+xml', 'rdf': rdf})).require('2001')
        return 'container-fallback'

    def subscribe_cmd(self, callback_base):
        return self.client.create(self.cmd, SUB, {'m2m:sub': {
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
        params = cmd.get('parameters')
        inputs = declared_inputs(self.config, op)
        if op not in (self.config.get('operations') or []):
            reason = 'unsupported_operation'
        elif self.config.get('command_format', 'empty-json') != 'empty-json':
            reason = 'command_format_mismatch'
        elif not isinstance(params, dict) or set(params) != set(inputs) or not all(
                value_matches(params[k], XSD + inputs[k]) for k in inputs):
            reason = 'invalid_parameters'
        elif op == 'turnOff':
            self.state = 'OFF'
        elif op == 'turnOn':
            self.state = 'ON'
        elif op == 'setLevel':
            self.state, self.level = 'ON', params.get('level')
        else:
            reason = 'not_implemented'
        ack = {'command_id': key, 'ae_id': self.name, 'status': 'failed' if reason else 'success',
               'operation': op, 'state': self.state, 'reason': reason}
        self.processed[key] = ack
        return ack

    def send_ack(self, ack):
        return self.client.create(self.name + '/ack', CIN, cin(ack)).require('2001')

    def unregister(self):
        self.client.remove_if_present(self.name)
