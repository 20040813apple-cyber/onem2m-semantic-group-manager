"""Manual recovery for an interrupted Week 2 session. No global reset."""
import argparse
import re
from src.om2m_client import OM2MClient


def valid_prefix(prefix):
    return re.fullmatch(r"w2_[0-9a-f]{8}_", prefix) is not None


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("prefix", help="exact session prefix printed by the run")
    parser.add_argument("--yes",action="store_true",help="delete only listed session resources")
    args=parser.parse_args()
    if not valid_prefix(args.prefix):
        parser.error("prefix must be w2_<8 lowercase hex digits>_")
    c=OM2MClient()
    discovered=[u for ty in (9,2) for u in c.get(f"?fu=1&ty={ty}").require("2000")["m2m:uril"] or []]
    names=[]
    names.extend(u.rstrip("/").rsplit("/",1)[-1] for u in discovered
                 if u.rstrip("/").rsplit("/",1)[-1].startswith(args.prefix))
    names.append(args.prefix+"sub_sgm_newae")
    existing=[]
    for name in dict.fromkeys(names):
        if c.get(name).rsc=="2000":
            existing.append(name)
    print("Session resources:",existing)
    if args.yes:
        for name in existing:
            c.remove_if_present(name)
            print("Removed:",name)
    else:
        print("Dry run; add --yes after confirming this exact session is yours and is no longer running.")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
