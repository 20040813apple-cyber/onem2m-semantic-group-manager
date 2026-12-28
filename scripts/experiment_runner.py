"""Live dynamic integration cases; writes measured evidence only after execution."""
import argparse
import json
import time
from pathlib import Path
from scripts.run_dynamic import options, create_runtime

ROOT = Path(__file__).resolve().parents[1]


def execute_cases(run, configs, timeout=45, cases=None):
    cases = [] if cases is None else cases
    expected = {"ae_01","ae_02"}
    def stage(label, mutate, target, dispatch=True):
        start = time.monotonic()
        mutate()
        observation = run.wait_members(target, timeout=timeout)
        elapsed = round((time.monotonic()-start)*1000,2)
        item = {"case":label,"expected":sorted(target),"membership_observed_ms":elapsed,**observation}
        if dispatch:
            item["command"] = run.dispatch(timeout=timeout)
            if not item["command"]["success"]:
                cases.append(item)
                raise RuntimeError("command mismatch in "+label)
        cases.append(item)
        print("[PASS]",label,sorted(target),flush=True)
    stage("initial_heterogeneous_devices", lambda:[run.add(c) for c in configs], expected)
    cfg = {**configs[0],"id":"ae_08"}
    expected = expected | {"ae_08"}
    stage("eligible_registration",lambda:run.add(cfg),expected)
    expected = expected | {"ae_03"}
    stage("location_change",lambda:run.modify("ae_03",{"floor":2}),expected)
    expected = expected - {"ae_02"}
    stage("member_removal",lambda:run.remove("ae_02"),expected)
    expected = expected | {"ae_06"}
    stage("missing_information_completed",lambda:run.modify("ae_06",{"floor":2}),expected)
    expected = expected - {"ae_01"}
    stage("command_format_change",lambda:run.modify("ae_01",{"command_format":"legacy"}),expected)
    stage("empty_group",lambda:[run.remove(n) for n in sorted(expected)],set())
    return cases


def main():
    p = options(argparse.ArgumentParser())
    p.add_argument("--timeout",type=float,default=45)
    args = p.parse_args()
    run, configs = create_runtime(args)
    report = {"status":"FAIL","selector":"provisional mock rules (not SPARQL)", "session":run.prefix,"cases":[]}
    started = False
    print("Session:", run.prefix, flush=True)
    try:
        run.start()
        started = True
        execute_cases(run,configs,args.timeout,report["cases"])
        report["status"] = "PASS"
    except Exception as exc:
        report["error"] = str(exc)
        print("[FAIL]",exc,flush=True)
    finally:
        if started:
            report["cleanup_errors"] = run.close()
        report["journal"] = run.journal
        report["acks"] = run.acks
        report["runtime_errors"] = run.errors
        if report.get("cleanup_errors") or report["runtime_errors"]:
            # Preserve test evidence but flag transient runtime/cleanup failures.
            report["status"] = "FAIL"
        (ROOT/"reports").mkdir(exist_ok=True)
        (ROOT/"reports/dynamic_experiment.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("Result:",report["status"],flush=True)
    return 0 if report["status"]=="PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
