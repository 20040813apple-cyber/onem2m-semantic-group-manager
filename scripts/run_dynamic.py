"""Interactive, long-running Week 2 device simulator (Ctrl+C to clean session)."""
import argparse
import json
import os
from pathlib import Path
from src.om2m_client import OM2MClient
from src.sgm.runtime import DynamicRuntime

ROOT = Path(__file__).resolve().parents[1]


def options(parser):
    parser.add_argument("--callback", default=os.getenv("CALLBACK_BASE","http://127.0.0.1:9090/notify"))
    parser.add_argument("--port", type=int, default=9090)
    parser.add_argument("--interval", type=float, default=5)
    return parser


def load_groups():
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted((ROOT/"config/groups").glob("*.json"))]


def create_runtime(args, method="full", groups=False):
    """groups=True manages every group in config/groups (kept out of the experiments)."""
    tasks = load_groups() if groups else [json.loads((ROOT/"config/dynamic_task.json").read_text(encoding="utf-8"))]
    devices = json.loads((ROOT/"config/dynamic_devices.json").read_text(encoding="utf-8"))
    runtime = DynamicRuntime(OM2MClient(), tasks[0], args.callback, args.port, args.interval, method=method,
                             extra_tasks=tasks[1:])
    return runtime, devices


def main():
    args = options(argparse.ArgumentParser()).parse_args()
    run, configs = create_runtime(args, groups=True)
    run.start()
    print("Session:", run.prefix, flush=True)
    try:
        for cfg in configs:
            run.add(cfg)
        print('Commands: status | send [GROUP_ID [turnOff|turnOn]] | add {JSON} | modify ae_03 {"floor":2} | drift ae_01 {"command_format":"legacy"} | remove ae_02 | quit', flush=True)
        while True:
            try:
                line = input("dynamic> ").strip()
            except EOFError:
                break
            if not line:
                continue
            try:
                action, _, rest = line.partition(" ")
                if action == "quit":
                    break
                if action == "status":
                    result = run.status()
                elif action == "send":
                    group, _, operation = rest.strip().partition(" ")
                    result = run.dispatch(task_id=group or None, operation=operation or None)
                elif action == "add":
                    run.add(json.loads(rest)); result = "created"
                elif action == "modify":
                    name, _, patch = rest.partition(" ")
                    run.modify(name,json.loads(patch)); result = "updated"
                elif action == "drift":
                    name, _, patch = rest.partition(" ")
                    run.drift(name,json.loads(patch)); result = "device changed, description left stale"
                elif action == "remove":
                    run.remove(rest); result = "removed"
                else:
                    result = "unknown action"
                print(json.dumps(result, indent=2), flush=True)
            except Exception as exc:
                print("ERROR:", exc, flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        cleanup = run.close()
        print("Cleanup:", cleanup or "OK", flush=True)
    return int(bool(cleanup))


if __name__ == "__main__":
    raise SystemExit(main())
