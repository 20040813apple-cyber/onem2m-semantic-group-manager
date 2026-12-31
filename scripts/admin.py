"""Admin AE: define tasks, send batch commands and inspect groups (needs scripts.run_sgm)."""
import argparse
import json
import time
import uuid
from pathlib import Path
from src.group_manager import GroupManager
from src.om2m_client import OM2MClient, AE, content
from src.sgm.group_updater import GroupUpdater
from src.sgm.manager import ADMIN_AE, SemanticGroupManager
from src.sgm.tasks import build_command


def ack_paths(c, ae):
    """Every stored ACK. /la is ambiguous on OM2M for instances created within one second."""
    found = c.get(ae + "/ack?fu=1&ty=4").require("2000")["m2m:uril"] or []
    return {f"{ae}/ack/{uri.rstrip('/').rsplit('/', 1)[-1]}" for uri in found}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("define", help="publish a task definition").add_argument("file", type=Path)
    sub.add_parser("undefine", help="delete a task and thereby its group").add_argument("task")
    sub.add_parser("status", help="members and pending AEs").add_argument("task")
    send = sub.add_parser("send", help="POST the task command to grp_<task>/fopt and collect ACKs")
    send.add_argument("task")
    send.add_argument("--operation", help="one of the task's operations (default: the first)")
    send.add_argument("--timeout", type=float, default=10)
    query = sub.add_parser("query", help="SPARQL over the current group members' descriptions")
    query.add_argument("task")
    query.add_argument("sparql")
    args = p.parse_args()
    c = OM2MClient()
    sgm = SemanticGroupManager(c, "http://unused.invalid")
    if c.get(ADMIN_AE).rsc == "4004":
        c.create("", AE, {"m2m:ae": {"rn": ADMIN_AE, "api": "N.sgm.admin", "rr": False}}).require("2001")
    if args.action == "define":
        task = json.loads(args.file.read_text(encoding="utf-8"))
        sgm.define_task(task)
        result = {"defined": task["id"]}
    elif args.action == "undefine":
        c.delete("sgm/tasks/task_" + args.task).require("2002")
        result = {"undefined": args.task}
    else:
        group = GroupManager(c, "grp_" + args.task)
        updater = GroupUpdater(c, group.name)
        members = updater.members() or set()
        if any(not m.startswith(c.member("")) for m in members):
            # The CSE answered with resource IDs; map them back to structured URIs.
            root = c.cse_path.rsplit("/", 1)[-1] + "/"
            containers = c.get("?fu=1&ty=3").require("2000")["m2m:uril"] or []
            updater.learn(c.member(uri.split(root, 1)[-1]) for uri in containers)
            members = updater.members() or set()
        members = sorted(members)
        if args.action == "status":
            r = c.latest("sgm/pending_" + args.task)
            result = {"group": group.name, "members": members,
                      "pending": content(r.data)["pending"] if r.rsc == "2000" else {}}
        elif args.action == "query":
            result = sgm.query_group(args.task, args.sparql, members)
        elif not members:
            result = {"sent": False, "reason": "group has no members"}
        else:
            task = content(c.latest("sgm/tasks/task_" + args.task).require("2000"))
            command = build_command(task, uuid.uuid4().hex, args.operation)
            waiting = {uri.rsplit("/", 2)[-2] for uri in members}
            seen = {ae: ack_paths(c, ae) for ae in waiting}
            group.send_command(command)
            acks, deadline = {}, time.monotonic() + args.timeout
            while waiting - set(acks) and time.monotonic() < deadline:
                for ae in waiting - set(acks):
                    for path in ack_paths(c, ae) - seen[ae]:
                        seen[ae].add(path)
                        ack = content(c.get(path).require("2000"))
                        if ack.get("command_id") == command["command_id"]:
                            acks[ae] = ack
                time.sleep(.1)
            result = {"sent": True, "command": command, "acks": acks, "no_ack": sorted(waiting - set(acks)),
                      "success": not waiting - set(acks) and all(a["status"] == "success" for a in acks.values())}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result is not None and (not isinstance(result, dict) or result.get("success", True)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
