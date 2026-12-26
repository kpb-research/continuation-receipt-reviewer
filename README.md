# Continuation receipt reviewer

A handoff is not proof that the next agent has the right revision. This offline helper proposes a guarded update to a fictional lane index. It rejects a stale predecessor, refuses reuse of a receipt ID with different content, treats an identical replay as NO_CHANGE, and ties the reviewer-stage marker to a builder check on the same full Git object IDs.

## Try it

Python 3.10+; standard library only. No account, network or deployment required.

```sh
cd continuation
python3 -B -m unittest -v test_update test_cli
python3 -ISB update.py outcome-a
python3 -ISB update.py outcome-a --expected SYN-ORIGINAL-001 --receipt demo-builder.json > /tmp/proposed-index.json
python3 -ISB update.py --index /tmp/proposed-index.json outcome-a --expected SYN-BUILDER-002 --receipt demo-review.json
```

The helper prints a proposed new index, not a write. The original lane index is unchanged. Change the expected predecessor to a wrong ID or change the proposed tree before the review: the operation refuses without output. Replaying the same receipt bytes returns NO_CHANGE. The unrelated fictional lane remains unchanged. The links and object IDs in the examples are fabricated; do not follow them.

## What the code establishes

The original continuation helper and its seven original tests are retained byte-for-byte. The synthetic index, receipt examples, CLI checks and README are new. See [source provenance](SOURCE.md).

This is a proposal validator, not a complete state machine. It checks syntax and the selected predecessor and builder-to-review candidate relationship. It does not authenticate receipts, inspect Git objects or actual evidence, enforce all workflow transitions, persist a record, dispatch an agent, switch accounts, or prove native interoperability. The original `KIMI_CHECKED` string is a software role marker, not an authenticated actor.

## AI Field Lab appendix

Open [the offline exhibit](field-lab/index.html) locally. Its six-section reading route is an actual source-derived static exhibit with fictional examples and unmeasured telemetry. It is not an automated orchestration product or a historical test report.

Run `python3 -B field-lab/check_exhibit.py` from the repository root to validate local references. No private original lane index, historical archive, case data, account links or private Git history is distributed.
