"""Browser dashboard on the local Compose network."""
import argparse
import json
import signal
from scripts.run_dynamic import ROOT, options, create_runtime
from src.dashboard import Dashboard, serve


def main():
    p=options(argparse.ArgumentParser())
    p.add_argument("--web-port",type=int,default=8501)
    args=p.parse_args()
    run, configs=create_runtime(args,groups=True)
    httpd=None
    started=False
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    try:
        dash=Dashboard(run,ROOT/"config/custom_devices.json")
        httpd=serve(dash,"0.0.0.0",args.web_port,ROOT/"web/dashboard.html")
        run.start()
        started=True
        print("Dashboard session:",run.prefix,flush=True)
        for cfg in configs:
            run.add(cfg)
        for problem in dash.load_custom():
            print("Custom device not restored:",problem,flush=True)
        for cfg in json.loads((ROOT/"config/group_devices.json").read_text(encoding="utf-8")):
            if run.name(cfg["id"]) not in run.sim.devices:      # a user-defined device keeps its name
                run.add(cfg)
        print("Dashboard ready on port",args.web_port,flush=True)
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if httpd:
            httpd.server_close()
        if started:
            print("Cleanup:",run.close() or "OK",flush=True)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
