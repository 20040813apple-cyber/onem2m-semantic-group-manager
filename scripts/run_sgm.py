"""Stand-alone SGM with the formal resource names (sgm, sub_sgm_newae, grp_<task>)."""
import argparse
import json
import queue
import signal
from pathlib import Path
from scripts.run_dynamic import ROOT, load_groups, options
from src.notification_server import NotificationServer
from src.om2m_client import OM2MClient
from src.sgm.manager import SemanticGroupManager


def main():
    p = options(argparse.ArgumentParser(description=__doc__))
    p.add_argument("--task", type=Path, action="append", help="task JSON to publish at start (repeatable)")
    p.add_argument("--groups", action="store_true", help="publish every group in config/groups")
    p.add_argument("--clean", action="store_true", help="on exit also delete sgm and the managed groups")
    args = p.parse_args()
    tasks = [json.loads(f.read_text(encoding="utf-8")) for f in args.task or ([] if args.groups else [ROOT/"config/dynamic_task.json"])]
    tasks += load_groups() if args.groups else []
    manager = SemanticGroupManager(OM2MClient(), args.callback.rstrip("/") + "/sgm", tasks, interval=args.interval)

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    with NotificationServer(port=args.port) as server:
        try:
            manager.start()
            print("SGM ready; native semanticDescriptor:", manager.native, flush=True)
            errors = 0
            while True:
                try:
                    path, event = server.events.get(timeout=.05)
                    if manager.handles(path):
                        manager.handle(path, event)
                except queue.Empty:
                    pass
                except (KeyError, TypeError, ValueError, RuntimeError) as exc:
                    print("notification error:", exc, flush=True)
                manager.tick()
                for entry in manager.journal:
                    if entry.get("changed"):
                        print(json.dumps({k: entry[k] for k in ("task", "reason", "added", "removed", "latency_ms")}), flush=True)
                for error in manager.errors[errors:]:
                    print("ERROR:", json.dumps(error, ensure_ascii=False), flush=True)
                # A service runs indefinitely; sgm/log is the durable record.
                manager.journal.clear()
                errors = len(manager.errors)
        except KeyboardInterrupt:
            pass
        finally:
            print("Cleanup:", manager.close(args.clean) or "OK", flush=True)


if __name__ == "__main__":
    main()
