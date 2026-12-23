#!/usr/bin/env python3
"""End-to-end Dojang demo on Stellar TESTNET.

Creates three demo keys (funded by friendbot), then runs three escrows through
the whole lifecycle with real transactions:

  A. happy path      — fund → client approves → release → freelancer writes work record → verify
  B. timeout refund  — fund → deadline passes → submit the pre-signed refund
  C. dispute         — fund → client refuses, arbiter sides with freelancer → release → record

Run:  python scripts/demo_testnet.py [--home .dojang]
Outputs a JSON summary to <home>/demo_run.json and prints a markdown table.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=str(ROOT / ".dojang"))
    ap.add_argument("--refund-wait", type=int, default=20, help="seconds until the refund contract's deadline")
    args = ap.parse_args()
    os.environ["DOJANG_HOME"] = args.home

    from dojang.config import explorer_tx, load_settings
    from dojang.service import Dojang

    settings = load_settings()
    dj = Dojang(settings=settings)
    out: dict = {"started_at": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), "contracts": {}}

    # --- demo keys (testnet only) -----------------------------------------
    keys = {}
    for alias in ("client", "freelancer", "arbiter"):
        if not dj.keys.has(alias):
            keys[alias] = dj.create_key(alias)["address"]
        else:
            keys[alias] = dj.keys.address(alias)
    out["keys"] = keys
    print("keys:", json.dumps(keys, indent=2))

    def record_contract(label: str, c) -> None:
        out["contracts"][label] = {
            "id": c.id,
            "title": c.title,
            "amount": c.amount,
            "status": c.status,
            "deadline": c.deadline_iso,
            "escrow": c.escrow_address,
            "tx": {k: {"hash": v, "url": explorer_tx(settings, v)} for k, v in c.tx.items()},
        }

    # --- A. happy path -----------------------------------------------------
    print("\n[A] happy path: fund → client approves → release → record")
    a = dj.new_contract(
        title="Landing page redesign",
        client="client",
        freelancer="freelancer",
        arbiter="arbiter",
        amount="120",
        deadline=int(time.time()) + 3600,
    )
    a = dj.fund_contract(a.id)
    a = dj.release(a.id, by="client")
    a = dj.record_work(a.id)
    record_contract("A_happy_path", a)

    # --- C. dispute: arbiter sides with the freelancer ---------------------
    print("\n[C] dispute: client refuses, arbiter sides with freelancer → release → record")
    c = dj.new_contract(
        title="REST API integration (dispute resolved for freelancer)",
        client="client",
        freelancer="freelancer",
        arbiter="arbiter",
        amount="50",
        deadline=int(time.time()) + 3600,
    )
    c = dj.fund_contract(c.id)
    c = dj.release(c.id, by="arbiter")
    c = dj.record_work(c.id)
    record_contract("C_dispute_arbiter_release", c)

    # --- B. timeout refund (pre-signed at funding time) --------------------
    print(f"\n[B] timeout refund: deadline in {args.refund_wait}s, then submit the pre-signed refund")
    b = dj.new_contract(
        title="Logo animation (missed deadline → refund)",
        client="client",
        freelancer="freelancer",
        arbiter="arbiter",
        amount="80",
        deadline=int(time.time()) + args.refund_wait,
    )
    b = dj.fund_contract(b.id)
    # Stellar checks time bounds against the ledger close time, which trails the
    # wall clock by a few seconds — wait a little past the deadline.
    wait = b.deadline - int(time.time()) + 8
    if wait > 0:
        print(f"  waiting {wait}s for the deadline (ledger close time)...")
        time.sleep(wait)
    for attempt in range(5):
        try:
            b = dj.refund_prepaid(b.id)
            break
        except Exception as exc:  # tx_too_early -> try again a few seconds later
            if attempt == 4:
                raise
            print(f"  refund not valid yet ({exc}); retrying in 4s")
            time.sleep(4)
    record_contract("B_timeout_refund", b)

    # --- verification & audit ----------------------------------------------
    verification = dj.verify_address(keys["freelancer"])
    audit_a = dj.audit(a.id)
    audit_b = dj.audit(b.id)
    out["freelancer_verify"] = verification
    out["audit"] = {"A": audit_a, "B": audit_b}
    out["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())

    Path(args.home).mkdir(parents=True, exist_ok=True)
    (Path(args.home) / "demo_run.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== SUMMARY ===")
    for label, c in out["contracts"].items():
        print(f"{label}: contract {c['id']} [{c['status']}] {c['amount']} XLM")
        for step, tx in c["tx"].items():
            print(f"   {step:<8} {tx['hash']}  {tx['url']}")
    print(f"freelancer work records verified: {verification['verified']}/{verification['count']}")
    for rec in verification["records"]:
        print(f"   {rec['ref']}: {rec['summary']} verified={rec['verified']} paid={rec.get('amount_paid')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
