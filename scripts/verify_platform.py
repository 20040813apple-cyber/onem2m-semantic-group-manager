"""Actual CSE capability probe; unsupported semantic features are optional."""
import argparse
import base64
import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode
from src.om2m_client import OM2MClient, AE, CNT, CIN, SUB, SMD, cin
from src.group_manager import GroupManager
from src.notification_server import NotificationServer

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--callback', default=os.getenv('CALLBACK_BASE', 'http://127.0.0.1:9090/notify'))
    p.add_argument('--port', type=int, default=9090)
    args = p.parse_args()
    c = OM2MClient()
    name = 'probe_' + uuid.uuid4().hex[:10]
    g = GroupManager(c, name + '_grp')
    results = {}
    created = []

    def probe(label, fn, optional=False):
        try:
            detail = fn()
            results[label] = {'status': 'PASS', 'detail': detail}
        except Exception as exc:
            results[label] = {'status': 'UNVERIFIED_OPTIONAL' if optional else 'FAIL', 'detail': str(exc)}
        print(label, results[label]['status'], flush=True)
        return results[label]['status'] == 'PASS'

    def create_ae():
        result = c.create('', AE, {'m2m:ae': {'rn': name, 'api': 'N.week1.probe', 'rr': False}}).require('2001')
        created.append(name)
        c.get(name).require('2000')
        return result

    def create_containers():
        for cnt in ('cmd', 'cmd2'):
            c.create(name, CNT, {'m2m:cnt': {'rn': cnt}}).require('2001')
            c.create(f'{name}/{cnt}', CIN, cin({'probe': True})).require('2001')
            c.latest(f'{name}/{cnt}').require('2000')
        return 'created and retrieved both containers and CINs'

    def group_ops():
        g.create_group([c.member(name+'/cmd'), c.member(name+'/cmd2')])
        created.append(g.name)
        initial = g.get_group()
        if initial.get('mtv') is not True or initial.get('cnm') != 2:
            raise RuntimeError(f'Unexpected validation/count: {initial}')
        updated = g.update_members([c.member(name+'/cmd')])
        if updated.get('cnm') != 1:
            raise RuntimeError(f'Unexpected updated count: {updated}')
        return updated

    def fanout():
        from src.om2m_client import content
        cmd = {'command_id': uuid.uuid4().hex, 'operation': 'turnOff', 'parameters': {}}
        out = g.send_command(cmd)
        if content(c.latest(name+'/cmd').require('2000')) != cmd:
            raise RuntimeError('Fan-out command not present in member')
        if content(c.latest(name+'/cmd2').require('2000')) == cmd:
            raise RuntimeError('Removed member received command')
        return out

    def subscription():
        with NotificationServer(port=args.port) as server:
            c.create(name+'/cmd', SUB, {'m2m:sub': {'rn': 'sub_probe', 'nu': [args.callback+'/probe'], 'nct': 1, 'enc': {'net':[3]}}}).require('2001')
            c.create(name+'/cmd', CIN, cin({'notification_probe': True})).require('2001')
            deadline = time.monotonic()+8
            while time.monotonic() < deadline and server.events.empty():
                time.sleep(.1)
            if server.events.empty():
                raise RuntimeError('No event notification; check callback URL/network')
            return {'received': server.received}

    payload = base64.b64encode((ROOT/'semantics/devices/ae_01.rdf').read_bytes()).decode()
    def semantic_descriptor():
        r = c.create(name, SMD, {'m2m:smd': {'rn': 'desc', 'dcrp': 'application/rdf+xml:1', 'dsp': payload}})
        r.require('2001')
        c.get(name+'/desc').require('2000')
        return c.update(name+'/desc', {'m2m:smd': {'dsp': payload}}).require('2004')

    def discovery():
        data = c.get('?fu=1&ty=2').require('2000')
        if name not in json.dumps(data):
            raise RuntimeError(f'Probe AE not found: {data}')
        return data

    def semantic_query():
        query = 'SELECT ?s WHERE { ?s a <urn:iot:ClassroomLamp> }'
        data = c.get(name+'?'+urlencode({'fu':1,'ty':24,'smf':query})).require('2000')
        if 'desc' not in json.dumps(data):
            raise RuntimeError(f'No matching descriptor in query result: {data}')
        return data

    try:
        if probe('CSEBase', lambda: c.get().require('2000')) and probe('AE', create_ae):
            if probe('Container/CIN', create_containers):
                if probe('Group create/update', group_ops):
                    probe('fanOutPoint', fanout)
                    if probe('Group delete', g.delete_group):
                        created.remove(g.name)
                probe('Subscription', subscription)
            probe('Discovery', discovery)
            if probe('SemanticDescriptor', semantic_descriptor, optional=True):
                probe('Semantic discovery', semantic_query, optional=True)
            else:
                results['Semantic discovery'] = {'status':'SKIPPED', 'detail':'Native descriptor probe did not pass; use RDF fallback'}
    finally:
        for resource in reversed(created):
            try:
                c.remove_if_present(resource)
            except Exception as exc:
                results['Cleanup '+resource] = {'status':'FAIL','detail':str(exc)}
        (ROOT/'reports').mkdir(exist_ok=True)
        (ROOT/'reports/platform.json').write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding='utf-8')
    required = {'CSEBase','AE','Container/CIN','Group create/update','fanOutPoint','Group delete','Subscription','Discovery'}
    return 0 if all(results.get(k,{}).get('status')=='PASS' for k in required) and not any(k.startswith('Cleanup') for k in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
