"""Two offline planning examples and two byte-bound handoff examples."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import re


def require(ok, reason="Unexpected fields or values. Check the example and try again."):
    if not ok:
        raise ValueError(reason)


def fields(value, keys):
    require(type(value) is dict and set(value) == set(keys))


def digest(raw):
    return sha256(raw.encode("utf-8")).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def tree(text):
    # This exercise has one versioned file, with the owner note kept separately.
    return digest("work.txt\0" + text)


def fixtures():
    data = Path(__file__).with_name("examples.json").read_bytes()
    require(sha256(data).hexdigest() == "124eecc5b634c234175a7dbabb03f853ace092a27c5910f136879db213fbd1a1",
            "Examples changed. Restore the original file, including line endings.")
    cases = json.loads(data)
    for case in cases.values():
        if "test_blobs" in case:
            for b in case["test_blobs"].values():
                require(digest(b["utf8"]) == b["sha256"], "Example bytes do not match their identifier.")
            case["tree_sha256"] = tree(case["test_blobs"]["candidate"]["utf8"])
    return cases


EXAMPLES = fixtures()
PLANS = {k: v for k, v in EXAMPLES.items() if "options" in v}
PROJECTS = {k: v for k, v in EXAMPLES.items() if "test_blobs" in v}


def decimal(x):
    # Display only. Keep exact fractions for ranking and all intermediate values.
    n = int(100 * x + Fraction(1, 2))
    return f"{n // 100}.{n % 100:02}"


def defaults(case):
    return {"jobs": str(case.get("accepted_needed", 1)), "rate": str(case["hourly_review_usd"]),
            "options": [{"fee": str(o["usd_per_attempt"]), "minutes": str(o["review_minutes"]),
                         "percent": decimal(100 * Fraction(str(o["usable_fraction"])))}
                        for o in case["options"]]}


def number(value, name, integer=False):
    pattern = r"[0-9]{1,6}" if integer else r"[0-9]{1,6}(?:\.[0-9]{1,2})?"
    require(type(value) is str and re.fullmatch(pattern, value),
            f"Enter {name} as a nonnegative number with up to six digits" +
            (" and no decimals." if integer else " and up to two decimal places."))
    return Fraction(value)


def plan(case, inputs):
    require(type(case) is str and case in PLANS)
    fields(inputs, ("jobs", "rate", "options"))
    options = PLANS[case]["options"]
    require(type(inputs["options"]) is list and len(inputs["options"]) == len(options))
    n = number(inputs["jobs"], "accepted jobs", True)
    require(n > 0, "Enter at least one accepted job.")
    rate = number(inputs["rate"], "hourly review cost")
    rows, costs = [], {}
    for info, o in zip(options, inputs["options"]):
        fields(o, ("fee", "minutes", "percent"))
        name = info["id"]
        fee = number(o["fee"], name + " fee")
        minutes = number(o["minutes"], name + " review minutes")
        p = number(o["percent"], name + " usable percent") / 100
        require(p <= 1, "Usability cannot exceed 100%.")
        burden = fee + rate * minutes / 60
        row = {"name": name, "usd_per_attempt": decimal(burden)}
        if p:
            attempts = n / p
            time = minutes * attempts
            cost = burden * attempts
            costs[name] = cost
            row.update(attempts=decimal(attempts), review_minutes=decimal(time),
                       fees_usd=decimal(fee * attempts), review_usd=decimal(rate * time / 60),
                       usd_per_accepted=decimal(burden / p), total_usd=decimal(cost),
                       exact_total_usd=str(cost), exact_usd_per_accepted=str(burden / p))
        else:
            row["reason"] = "No accepted jobs possible at 0% usability."
        rows.append(row)
    winners = [k for k, v in costs.items() if v == min(costs.values())]
    if not winners:
        decision = "Neither method can deliver an accepted job."
    elif len(winners) == 2:
        decision = f"Both methods tie at an estimated ${decimal(min(costs.values()))} total."
    else:
        delta = max(costs.values()) - min(costs.values())
        why = ("the only feasible method" if len(costs) == 1 else
               ("saves less than one cent" if delta < Fraction(1, 100) else f"saves ${decimal(delta)}"))
        decision = f"Choose {winners[0]} at an estimated ${decimal(min(costs.values()))} total ({why})."
    return {"kind": "plan", "case": case, "inputs": inputs, "rows": rows, "winners": winners,
            "decision": decision, "basis": "Planning only. Total USD = accepted jobs × "
            "(fee + hourly rate × review minutes / 60) / (usable percent / 100). "
            "Each attempt incurs both costs. Independent retries at unchanged rates. "
            "No setup costs. Sequential review. Rounded for display only."}


def binding(case):
    project = PROJECTS[case]
    blobs = project["test_blobs"]
    return {**{k: blobs[k]["sha256"] for k in ("predecessor", "candidate", "evidence")},
            "tree": project["tree_sha256"]}


def workspace(key):
    fields(key, ("case", "initial", "copy"))
    case = key["case"]
    require(type(case) is str and case in PROJECTS)
    blobs = PROJECTS[case]["test_blobs"]
    require(key["initial"] in ("predecessor", "newer") and key["initial"] in blobs)
    require(type(key["copy"]) is str and re.fullmatch("[0-9a-f]{16}", key["copy"]))
    return blobs


def content(blobs, name):
    return {"work.txt": blobs[name], "owner_note": blobs["owner_note"],
            "tree_sha256": tree(blobs[name]["utf8"])}


def attempt(key, previous, request):
    blobs = workspace(key)
    pins = binding(key["case"])
    fields(request, ("id", "expected", "work", "proof"))
    fields(request["expected"], pins)
    require(type(request["id"]) is str and re.fullmatch("[a-zA-Z0-9_.-]{1,64}", request["id"]),
            "Use a request ID of 1–64 letters, digits, dots, underscores or dashes.")
    for x in request["expected"].values():
        require(type(x) is str and re.fullmatch("[0-9a-f]{64}", x), "Enter all 64 lowercase SHA-256 digits.")
    for x in (request["work"], request["proof"]):
        require(type(x) is str and len(x.encode()) <= 2048, "Each observation must fit in 2048 UTF-8 bytes.")
    before = content(blobs, "candidate" if previous else key["initial"])
    observed = {"predecessor": before["work.txt"]["sha256"], "candidate": digest(request["work"]),
                "tree": tree(request["work"]), "evidence": digest(request["proof"])}
    after, status = before, "HOLD"
    if previous and previous["id"] == request["id"]:
        if request == previous:
            status, reason = "NO_CHANGE", "Exact retry of the saved request. The work is already current."
        else:
            reason = "Request ID reused with different details. Inspect the saved request."
    elif observed["predecessor"] != request["expected"]["predecessor"]:
        reason = "Stale predecessor. Check the current work before continuing."
    elif request["expected"] != pins:
        reason = "The proposed identifiers differ from the pinned transition. Restore the supplied identifiers."
    elif observed["tree"] != pins["tree"] or observed["candidate"] != pins["candidate"]:
        reason = "Candidate tree mismatch. Supply the exact work.txt bytes, including the final newline."
    elif observed["evidence"] != pins["evidence"]:
        reason = "Evidence mismatch. Check the source and supply the exact evidence bytes."
    else:
        status, reason = "APPLIED", "All pins match. Only work.txt changed in this local copy."
        after = content(blobs, "candidate")
    return {"kind": "receipt", "workspace": key, "project": PROJECTS[key["case"]]["project"],
            "scope": "Fictional UTF-8 files, SHA-256. No Git operations or authentication.",
            "pinned": pins, "request": request, "observed": observed, "previous": previous,
            "before": before, "after": after, "status": status, "reason": reason}


def verify(receipt):
    require(type(receipt) is dict)
    if receipt.get("kind") == "plan":
        expected = plan(receipt.get("case"), receipt.get("inputs"))
    else:
        key, prev = receipt.get("workspace"), receipt.get("previous")
        if prev is not None:
            require(attempt(key, None, prev)["status"] == "APPLIED")
        expected = attempt(key, prev, receipt.get("request"))
    require(canonical(expected) == canonical(receipt), "This file does not match its recalculated result.")
    return expected
