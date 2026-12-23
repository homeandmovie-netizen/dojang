"""Command line interface: `python -m dojang ...`."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone

from .config import explorer_tx, load_settings
from .horizon import HorizonError
from .service import Dojang, DojangError


def _parse_deadline(value: str) -> int:
    """Accept 'in:<seconds>' or an ISO-8601 timestamp (UTC assumed if no offset)."""
    value = value.strip()
    if value.startswith("in:"):
        seconds = int(value[3:])
        if seconds <= 0:
            raise argparse.ArgumentTypeError("in:<seconds> must be positive")
        return int(time.time()) + seconds
    try:
        text = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"bad deadline: {value}") from exc


def _print_contract(dj: Dojang, c, settings) -> None:
    print(f"contract {c.id}  [{c.status}]  {c.title}")
    print(f"  amount   : {c.amount} XLM")
    print(f"  deadline : {c.deadline_iso} (unix {c.deadline})")
    print(f"  client   : {c.client_address} ({c.client_alias})")
    print(f"  freelancer: {c.freelancer_address} ({c.freelancer_alias})")
    print(f"  arbiter  : {c.arbiter_address} ({c.arbiter_alias})")
    if c.escrow_address:
        print(f"  escrow   : {c.escrow_address}")
    for name, h in c.tx.items():
        print(f"  tx.{name:<8}: {h}  {explorer_tx(settings, h)}")
    if c.refund_xdr:
        print("  refund   : pre-signed, time-locked (valid from the deadline)")


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    dj = Dojang(settings=settings)

    p = argparse.ArgumentParser(prog="dojang", description="Dojang — milestone escrow on Stellar")
    sub = p.add_subparsers(dest="cmd", required=True)

    k = sub.add_parser("keys", help="demo key management")
    ksub = k.add_subparsers(dest="kcmd", required=True)
    kn = ksub.add_parser("new", help="create a keypair (funded by friendbot on testnet)")
    kn.add_argument("alias")
    kn.add_argument("--no-fund", action="store_true")
    ksub.add_parser("list", help="list aliases")

    c = sub.add_parser("contract", help="escrow lifecycle")
    csub = c.add_subparsers(dest="ccmd", required=True)
    cn = csub.add_parser("new")
    cn.add_argument("--title", required=True)
    cn.add_argument("--client", required=True, help="keystore alias")
    cn.add_argument("--freelancer", required=True, help="keystore alias")
    cn.add_argument("--arbiter", required=True, help="keystore alias")
    cn.add_argument("--amount", required=True, help="XLM amount")
    cn.add_argument("--deadline", required=True, help="in:<seconds> or ISO-8601 timestamp")
    csub.add_parser("list")
    for name in ("fund", "status", "audit", "record"):
        cp = csub.add_parser(name)
        cp.add_argument("contract_id")
    cr = csub.add_parser("release")
    cr.add_argument("contract_id")
    cr.add_argument("--by", choices=["client", "arbiter"], default="client")
    crf = csub.add_parser("refund")
    crf.add_argument("contract_id")
    crf.add_argument("--disputed", action="store_true", help="arbiter sides with the client before the deadline")

    v = sub.add_parser("verify", help="verify a freelancer's on-chain work records")
    v.add_argument("address")

    w = sub.add_parser("web", help="run the local web UI")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8765)

    a = p.parse_args(argv)
    try:
        if a.cmd == "keys":
            if a.kcmd == "new":
                info = dj.create_key(a.alias, fund=not a.no_fund)
                print(f"{info['alias']}: {info['address']}  (friendbot funded: {info['funded']})")
            else:
                for row in dj.list_keys():
                    print(f"{row['alias']:<12} {row['address']}")
        elif a.cmd == "contract":
            if a.ccmd == "new":
                contract = dj.new_contract(
                    title=a.title,
                    client=a.client,
                    freelancer=a.freelancer,
                    arbiter=a.arbiter,
                    amount=a.amount,
                    deadline=_parse_deadline(a.deadline),
                )
                _print_contract(dj, contract, settings)
                print("\nnext: python -m dojang contract fund " + contract.id)
            elif a.ccmd == "list":
                for contract in dj.store.all():
                    print(f"{contract.id}  {contract.status:<8}  {contract.amount:>10} XLM  {contract.title}")
            elif a.ccmd == "fund":
                _print_contract(dj, dj.fund_contract(a.contract_id), settings)
            elif a.ccmd == "release":
                _print_contract(dj, dj.release(a.contract_id, by=a.by), settings)
            elif a.ccmd == "refund":
                contract = dj.refund_disputed(a.contract_id) if a.disputed else dj.refund_prepaid(a.contract_id)
                _print_contract(dj, contract, settings)
            elif a.ccmd == "record":
                _print_contract(dj, dj.record_work(a.contract_id), settings)
            elif a.ccmd == "status":
                print(json.dumps(dj.live_status(a.contract_id), indent=2, ensure_ascii=False))
            elif a.ccmd == "audit":
                print(json.dumps(dj.audit(a.contract_id), indent=2, ensure_ascii=False))
        elif a.cmd == "verify":
            print(json.dumps(dj.verify_address(a.address), indent=2, ensure_ascii=False))
        elif a.cmd == "web":
            from .web import create_app

            app = create_app(dj)
            print(f"Dojang UI on http://{a.host}:{a.port}  (DOJANG_HOME={settings.home})")
            app.run(host=a.host, port=a.port, debug=False)
        return 0
    except (DojangError, HorizonError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
