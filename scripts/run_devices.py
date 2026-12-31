"""Stand-alone simulated lamps (ADN-AEs) that know nothing about the SGM."""
import argparse
import json
import os
import queue
import signal
import threading
from pathlib import Path
from scripts.run_dynamic import ROOT
from src.device_simulator import DeviceSimulator
from src.notification_server import NotificationServer, notification_content
from src.om2m_client import OM2MClient


def serve_commands(server, sim, lock, stop):
    while not stop.is_set():
        try:
            path, event = server.events.get(timeout=.1)
            name = path.rsplit("/", 1)[-1]
            with lock:
                rep = notification_content(event)
                if rep is None and name in sim.devices:
                    r = sim.client.latest(sim.devices[name].cmd)
                    rep = r.data if r.rsc == "2000" else None
                ack = sim.handle_command(name, rep) if rep else None
            if ack:
                print("ACK", json.dumps(ack), flush=True)
        except queue.Empty:
            pass
        except Exception as exc:
            print("ERROR:", exc, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--callback", default=os.getenv("DEVICE_CALLBACK_BASE", "http://127.0.0.1:9091/notify"))
    p.add_argument("--port", type=int, default=9091)
    p.add_argument("--devices", type=Path, default=ROOT/"config/experiment_scenario.json")
    p.add_argument("--native-smd", action="store_true", help="CSE supports <semanticDescriptor> (ty=24)")
    args = p.parse_args()
    configs = json.loads(args.devices.read_text(encoding="utf-8"))
    configs = configs["devices"] if isinstance(configs, dict) else configs
    sim = DeviceSimulator(OM2MClient(), args.callback, args.native_smd)
    lock, stop = threading.Lock(), threading.Event()

    def terminate(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    with NotificationServer(port=args.port) as server:
        worker = threading.Thread(target=serve_commands, args=(server, sim, lock, stop), daemon=True)
        worker.start()
        try:
            for cfg in configs:
                with lock:
                    sim.add(cfg)
            print("Devices ready:", ", ".join(sim.devices), flush=True)
            print('Commands: add {JSON} | modify NAME {JSON} | drift NAME {JSON} | remove NAME | quit', flush=True)
            while True:
                try:
                    line = input().strip()
                except EOFError:
                    stop.wait()       # no terminal: keep serving until terminated
                action, _, rest = line.partition(" ")
                if action == "quit":
                    break
                try:
                    with lock:
                        if action == "add":
                            sim.add(json.loads(rest))
                        elif action in ("modify", "drift"):
                            name, _, patch = rest.partition(" ")
                            getattr(sim, action)(name, json.loads(patch))
                        elif action == "remove":
                            sim.remove(rest)
                        else:
                            raise ValueError("unknown command")
                    print("OK", flush=True)
                except Exception as exc:
                    print("ERROR:", repr(exc), flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join()
            for name in sorted(sim.owned):
                sim.remove(name)


if __name__ == "__main__":
    main()
