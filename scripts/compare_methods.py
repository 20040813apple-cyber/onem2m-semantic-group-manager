"""Run one scenario with three grouping methods and measure them against a fixed ground truth.

fixed    members picked correctly by hand at the start, never updated
semantic SPARQL class/location match only
full     proposed method: semantic match + operation compatibility + ACK feedback
"""
import argparse
import csv
import json
import time
from pathlib import Path
from scripts.run_dynamic import ROOT, options
from src.om2m_client import OM2MClient
from src.sgm.runtime import DynamicRuntime

METHODS = ("fixed", "semantic", "full")
TITLES = {"fixed": "固定人工群組", "semantic": "僅依語義條件", "full": "本研究方法"}


def run_method(run, scenario, timeout):
    """Return one measurement row per stage."""
    rows = []
    fixed = run.method == "fixed"
    for stage in scenario["stages"]:
        actions = stage["actions"]
        if stage["id"] == "initial":
            actions = [["add", d] for d in scenario["devices"]]
        journal_before = len(run.journal)
        started = time.time()
        for name, *args in actions:
            getattr(run, name)(*args)
        mutated = run.mutated_at
        if fixed and stage["id"] == "initial":
            run.fix_group(stage["expected"])
        elif not fixed:
            # Without a change there is nothing to wait for except follow-up of earlier ACKs.
            run.wait_settled(mutated if actions else 0, timeout)
        truth, members = set(stage["expected"]), run.members()
        changes = [j for j in run.journal[journal_before:] if j.get("changed") and j["time"] >= started]
        sent = run.dispatch(timeout=timeout, preflight=False)
        acks = {a["ae_id"].removeprefix(run.prefix): a for a in sent["acks"]}
        succeeded = {n for n, a in acks.items() if a["status"] == "success"}
        rows.append({
            "stage": stage["id"], "title": stage["title"],
            "expected": sorted(truth), "members": sorted(members),
            "recall": len(members & truth) / len(truth) if truth else 1.0,
            "false_join_rate": len(members - truth) / len(members) if members else 0.0,
            # Change visible in the <group>, counted from the end of the triggering request.
            "update_latency_ms": round(max(0, changes[-1]["time"] - mutated) * 1000, 1) if changes and stage["actions"] else None,
            "commands_sent": len(members),
            # Sent to a member that is gone or answered with a failure.
            "incompatible_sent": len(members - succeeded),
            # Executed, but by a device outside the task's scope.
            "wrong_execution": len(succeeded - truth),
            "executed": len(succeeded & truth),
            "failures": {n: (acks[n]["reason"] if n in acks else "no_ack") for n in sorted(members - succeeded)}})
        if not fixed:
            run.wait_settled(0, timeout)
    return rows


def summarize(rows):
    total = lambda key: sum(r[key] for r in rows)
    truth = sum(len(r["expected"]) for r in rows)
    joined = sum(len(set(r["members"]) - set(r["expected"])) for r in rows)
    found = sum(len(set(r["members"]) & set(r["expected"])) for r in rows)
    delays = sorted(r["update_latency_ms"] for r in rows if r["update_latency_ms"] is not None)
    return {"recall": round(found / truth, 4), "false_join_rate": round(joined / max(1, total("commands_sent")), 4),
            "commands_sent": total("commands_sent"), "incompatible_sent": total("incompatible_sent"),
            "wrong_execution": total("wrong_execution"),
            "execution_success_rate": round(total("executed") / truth, 4),
            "median_latency_ms": delays[len(delays) // 2] if delays else None,
            "max_latency_ms": delays[-1] if delays else None}


def main():
    p = options(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    p.add_argument("--timeout", type=float, default=20)
    p.add_argument("--scenario", type=Path, default=ROOT/"config/experiment_scenario.json")
    args = p.parse_args()
    scenario = json.loads(args.scenario.read_text(encoding="utf-8"))
    task = json.loads((ROOT/"config/dynamic_task.json").read_text(encoding="utf-8"))
    report = {"status": "PASS", "interval_s": args.interval, "methods": {}}
    for method in METHODS:
        run = DynamicRuntime(OM2MClient(), task, args.callback, args.port, args.interval, method=method)
        entry = report["methods"][method] = {"session": run.prefix, "rows": []}
        started = False
        try:
            run.start()
            started = True
            entry["rows"] = run_method(run, scenario, args.timeout)
            entry["summary"] = summarize(entry["rows"])
        except Exception as exc:
            entry["error"] = str(exc)
        finally:
            if started:
                entry["cleanup_errors"] = run.close()
        entry["runtime_errors"] = run.errors
        if entry.get("error") or entry.get("cleanup_errors") or entry["runtime_errors"]:
            report["status"] = "FAIL"
        print(f"[{method}]", entry.get("error") or json.dumps(entry["summary"]), flush=True)
    out = ROOT/"reports"
    out.mkdir(exist_ok=True)
    (out/"method_comparison.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(out/"method_comparison.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        keys = ["recall", "false_join_rate", "update_latency_ms", "commands_sent", "incompatible_sent", "wrong_execution", "executed"]
        w.writerow(["method", "stage", "title", "expected", "members", *keys])
        for method, entry in report["methods"].items():
            for r in entry["rows"]:
                w.writerow([method, r["stage"], r["title"], " ".join(r["expected"]), " ".join(r["members"]), *(r[k] for k in keys)])
    print("Result:", report["status"], "-> reports/method_comparison.json, .csv", flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
