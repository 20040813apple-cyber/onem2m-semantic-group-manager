"""Browser dashboard on the local Compose network."""
import argparse
import signal
from scripts.run_dynamic import ROOT, options, create_runtime
from src.dashboard import Dashboard, serve


def main():
    p=options(argparse.ArgumentParser())
    p.add_argument("--web-port",type=int,default=8501)
    args=p.parse_args()
    run, configs=create_runtime(args)
    httpd=None
    started=False
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    try:
        httpd=serve(Dashboard(run),"0.0.0.0",args.web_port,ROOT/"web/dashboard.html")
        run.start()
        started=True
        print("Dashboard session:",run.prefix,flush=True)
        for cfg in configs:
            run.add(cfg)
        run.wait_members(["ae_01","ae_02"],timeout=45)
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
