"""End-to-end live OM2M smoke test. Execute from repo root as a module."""
import argparse
import json
import os
import queue
import time
import uuid
from pathlib import Path
from src.om2m_client import OM2MClient, CIN, cin, content
from src.device_ae import DeviceAE
from src.group_manager import GroupManager
from src.notification_server import NotificationServer, notification_content

ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)
    print('[PASS]', message, flush=True)


def wait_acks(server, devices, command, expected, timeout):
    """Process notifications until expected ACKs, checking non-members too."""
    deadline = time.monotonic() + timeout
    acks = {}
    while time.monotonic() < deadline:
        try:
            path, event = server.events.get(timeout=min(0.5, max(0.01, deadline - time.monotonic())))
        except queue.Empty:
            continue
        device = devices.get(path.rsplit('/', 1)[-1])
        if not device:
            continue
        rep = notification_content(event)
        if rep is None:
            # Some OM2M releases send only the changed resource URI.
            r = device.client.latest(device.name + '/cmd')
            if r.rsc != '2000':
                continue
            rep = r.data
        try:
            cmd = content(rep)
        except (KeyError, TypeError, ValueError):
            continue
        if cmd.get('command_id') != command['command_id']:
            continue
        if device.name in acks:
            continue
        ack = device.execute_command(cmd)
        # Read the exact resource: OM2M's /la is ambiguous for two ACKs within one second.
        rn = device.send_ack(ack)['m2m:cin']['rn']
        stored = content(device.client.get(f'{device.name}/ack/{rn}').require('2000'))
        check(stored == ack, f'{device.name} acknowledgement stored')
        acks[device.name] = ack
        if not set(acks) <= expected:
            raise RuntimeError(f'Unexpected device received command: {set(acks)-expected}')
        if set(acks) == expected:
            # Small quiet window to detect incorrectly targeted notifications.
            deadline = min(deadline, time.monotonic() + 1.0)
    check(set(acks) == expected, f'ACK members = {sorted(expected)} (actual {sorted(acks)})')
    check(all(a['status'] == 'success' for a in acks.values()), 'Every targeted device executed successfully')
    for name, dev in devices.items():
        latest = dev.client.latest(name + '/cmd')
        if name not in expected and latest.rsc == '2000':
            check(content(latest.data).get('command_id') != command['command_id'], f'{name} did not receive this command')
        elif name not in expected:
            check(latest.rsc == '4004', f'{name} has no command')
    return acks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--callback', default=os.getenv('CALLBACK_BASE', 'http://127.0.0.1:9090/notify'))
    parser.add_argument('--port', type=int, default=9090)
    parser.add_argument('--timeout', type=float, default=12)
    parser.add_argument('--native-smd', action='store_true')
    parser.add_argument('--keep', action='store_true', help='keep created resources for screenshots')
    args = parser.parse_args()
    c = OM2MClient()
    configs = json.loads((ROOT/'config/devices.json').read_text(encoding='utf-8'))
    devices = {cfg['id']: DeviceAE(c, cfg) for cfg in configs}
    g = GroupManager(c)
    created = []
    report = {'status': 'FAILED', 'steps': []}
    try:
        c.get().require('2000')
        check(True, 'IN-CSE reachable')
        for name in [*devices, g.name]:
            check(c.get(name).rsc == '4004', f'{name} is unused (reset existing demo resources explicitly)')
        with NotificationServer(port=args.port) as server:
            for dev in devices.values():
                dev.register()
                created.append(dev.name)
                dev.create_resources()
                mode = dev.describe(ROOT/'semantics/devices'/f'{dev.name}.rdf', args.native_smd)
                dev.subscribe_cmd(args.callback)
                check(True, f'{dev.name} registered, descriptor={mode}, cmd subscription created')
            def dispatch(operation, expected, group=True):
                cmd = {'command_id': uuid.uuid4().hex, 'operation': operation, 'parameters': {}}
                result = g.send_command(cmd) if group else c.create('ae_01/cmd', CIN, cin(cmd)).require('2001')
                acks = wait_acks(server, devices, cmd, expected, args.timeout)
                report['steps'].append({'command': cmd, 'expected': sorted(expected), 'dispatch_response': result, 'acks': acks})
            dispatch('turnOff', {'ae_01'}, group=False)
            dispatch('turnOn', {'ae_01'}, group=False)
            g.create_group([devices[n].member for n in ('ae_01','ae_02')])
            created.append(g.name)
            info = g.get_group()
            check(info['cnm'] == 2 and info.get('mtv') is True, 'Group has two validated container members')
            report['initial_group'] = info
            dispatch('turnOff', {'ae_01','ae_02'})
            check([d.state for d in devices.values()] == ['OFF','OFF','ON'], 'Only initial group turned off')
            info = g.update_members([devices[n].member for n in ('ae_02','ae_03')])
            check(info['cnm'] == 2, 'Removed ae_01 and added ae_03')
            report['updated_group'] = info
            dispatch('turnOn', {'ae_02','ae_03'})
            check([d.state for d in devices.values()] == ['OFF','ON','ON'], 'Removed member unaffected')
            if not args.keep:
                g.delete_group()
                created.remove(g.name)
                check(c.get(g.name).rsc == '4004' and c.get('ae_01').rsc == '2000', 'Group deletion leaves AEs intact')
            report['status'] = 'PASS' if not args.keep else 'PASS_KEEP (deletion not tested)'
    except Exception as exc:
        report['error'] = str(exc)
        print('[FAIL]', exc, flush=True)
    finally:
        if not args.keep:
            for name in reversed(created):
                try:
                    c.remove_if_present(name)
                except Exception as exc:
                    report.setdefault('cleanup_errors', []).append(str(exc))
        (ROOT/'reports').mkdir(exist_ok=True)
        (ROOT/'reports/demo_group.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print('Result:', report['status'])
    return 0 if report['status'].startswith('PASS') and not report.get('cleanup_errors') else 1


if __name__ == '__main__':
    raise SystemExit(main())
