"""Offline helper for the KPB continuation index. No network or dispatch."""
import argparse
import json
import re
import sys
from urllib.parse import urlsplit
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = {"receipt", "head", "tree", "stage", "next", "evidence"}
STAGES = {"PREPARED", "ACK", "RESUMED", "PRODUCER_RESULT", "BUILDER_CHECKED",
          "KIMI_CHECKED", "HOLD", "PARKED"}
SHA = re.compile(r"[0-9a-f]{40}")
ID = re.compile(r"[A-Za-z0-9_.-]{1,120}")

def validate(row):
    if type(row) is not dict or set(row) != FIELDS:
        raise ValueError("wrong record fields")
    if not isinstance(row["receipt"], str) or not ID.fullmatch(row["receipt"]):
        raise ValueError("invalid receipt ID")
    for key in ("head", "tree"):
        if not isinstance(row[key], str) or not SHA.fullmatch(row[key]):
            raise ValueError("full Git object IDs required")
    if row["stage"] not in STAGES:
        raise ValueError("invalid evidence stage")
    if not isinstance(row["next"], str) or not row["next"].strip() or len(row["next"]) > 320 or any(ord(c) < 32 for c in row["next"]):
        raise ValueError("require one short next action")
    u = urlsplit(row["evidence"])
    if (u.scheme != "https" or u.netloc not in {"drive.google.com", "docs.google.com", "github.com"}
            or u.query or u.fragment or not u.path.startswith("/") or u.path == "/"):
        raise ValueError("use a clean approved evidence locator")

def propose(current, lane, expected, row):
    if lane not in current:
        raise ValueError("unknown lane")
    validate(row)
    old = current[lane]["record"]
    if old is not None and old["receipt"] == row["receipt"]:
        if old == row:
            return None
        raise ValueError("same receipt changed; reconcile source before retry")
    if expected != (old["receipt"] if old else "NONE"):
        raise ValueError("stale predecessor; fetch and reconcile")
    if row["stage"] == "KIMI_CHECKED":
        if not old or old["stage"] != "BUILDER_CHECKED" or any(old[k] != row[k] for k in ("head","tree")):
            raise ValueError("Kimi review requires builder check on same candidate")
    return {**current[lane], "record": row}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--index", type=Path, default=HERE / "lanes.json")
    p.add_argument("lane")
    p.add_argument("--expected")
    p.add_argument("--receipt", type=Path, help="JSON pointer only, not raw H3")
    a = p.parse_args()
    current = json.loads(a.index.read_text(encoding="utf-8"))
    if a.lane not in current:
        raise ValueError("unknown lane")
    if not a.receipt:
        print(json.dumps(current[a.lane], ensure_ascii=False, indent=2))
        return
    if a.expected is None:
        p.error("--expected is required when proposing an update")
    row = json.loads(a.receipt.read_text(encoding="utf-8"))
    proposal = propose(current, a.lane, a.expected, row)
    if proposal is None:
        print("NO_CHANGE", file=sys.stderr)
        return
    current[a.lane] = proposal
    print(json.dumps(current, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError) as error:
        sys.exit(f"HOLD: {error}")
