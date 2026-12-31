from .om2m_client import GRP, CIN, cin


class GroupManager:
    def __init__(self, client, name='grp_off2fCls', label=None):
        self.client, self.name = client, name
        self.label = label or 'task:' + name.rsplit('grp_', 1)[-1]

    def create_group(self, members):
        return self.client.create('', GRP, {'m2m:grp': {
            'rn': self.name, 'mt': 3, 'mnm': 100, 'mid': list(dict.fromkeys(members)),
            'csy': 1, 'lbl': [self.label]}}).require('2001')

    def get_group(self):
        return self.client.get(self.name).require('2000')['m2m:grp']

    def update_members(self, members):
        self.client.update(self.name, {'m2m:grp': {'mid': list(dict.fromkeys(members))}}).require('2004')
        return self.get_group()

    def send_command(self, command):
        # The top-level response is NOT evidence of device execution.
        return self.client.create(self.name + '/fopt', CIN, cin(command)).require('2000', '2001')

    def delete_group(self):
        return self.client.delete(self.name).require('2002')
