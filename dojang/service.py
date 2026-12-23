"""Dojang service layer: the escrow lifecycle on top of Stellar primitives."""

from __future__ import annotations

import base64
import time
from datetime import datetime, timezone
from typing import Any

from stellar_sdk import Keypair, TransactionEnvelope

from . import escrow as ex
from .config import Settings, load_settings
from .horizon import Horizon, HorizonError
from .keystore import Keystore, KeystoreError
from .store import (
    STATUS_DRAFT,
    STATUS_LOCKED,
    STATUS_REFUNDED,
    STATUS_RELEASED,
    Contract,
    Store,
    utc_now_iso,
)

MIN_AMOUNT = 1.0


class DojangError(Exception):
    """A user-facing error from the escrow flow."""


class Dojang:
    def __init__(
        self,
        settings: Settings | None = None,
        keystore: Keystore | None = None,
        store: Store | None = None,
        horizon: Horizon | None = None,
    ):
        self.settings = settings or load_settings()
        self.keys = keystore or Keystore.in_home(self.settings.home)
        self.store = store or Store.in_home(self.settings.home)
        self.horizon = horizon or Horizon(self.settings)

    # ------------------------------------------------------------------ keys
    def create_key(self, alias: str, fund: bool = True) -> dict:
        try:
            address = self.keys.create(alias)
        except KeystoreError as exc:
            raise DojangError(str(exc)) from exc
        funded = False
        if fund:
            if not self.settings.is_testnet:
                raise DojangError("friendbot funding is only available on testnet")
            self.horizon.fund_with_friendbot(address)
            funded = True
        return {"alias": alias, "address": address, "funded": funded}

    def list_keys(self) -> list[dict]:
        out = []
        for alias in self.keys.aliases():
            out.append({"alias": alias, "address": self.keys.address(alias)})
        return out

    def keypair(self, alias: str) -> Keypair:
        try:
            return self.keys.keypair(alias)
        except KeystoreError as exc:
            raise DojangError(str(exc)) from exc

    # -------------------------------------------------------------- contracts
    def new_contract(
        self,
        title: str,
        client: str,
        freelancer: str,
        arbiter: str,
        amount: str | float,
        deadline: int,
        memo: str | None = None,
    ) -> Contract:
        if not title.strip():
            raise DojangError("title is required")
        amount_str = ex.fmt_amount(amount)
        if float(amount_str) < MIN_AMOUNT:
            raise DojangError(f"amount must be at least {MIN_AMOUNT} XLM")
        if deadline <= int(time.time()):
            raise DojangError("deadline must be in the future")
        addresses = {}
        for role, alias in (("client", client), ("freelancer", freelancer), ("arbiter", arbiter)):
            kp = self.keypair(alias)
            addresses[role] = kp.public_key
        if len(set(addresses.values())) != 3:
            raise DojangError("client, freelancer and arbiter must be three different keys")
        contract = Contract(
            id=self.store.new_id(),
            title=title.strip(),
            amount=amount_str,
            deadline=int(deadline),
            client_alias=client,
            freelancer_alias=freelancer,
            arbiter_alias=arbiter,
            client_address=addresses["client"],
            freelancer_address=addresses["freelancer"],
            arbiter_address=addresses["arbiter"],
        )
        self.store.add(contract)
        return contract

    # ------------------------------------------------------------------- fund
    def fund_contract(self, contract_id: str) -> Contract:
        """Lock the client's money into a 2-of-3 escrow and pre-sign the refund."""
        c = self.store.get(contract_id)
        if c.status != STATUS_DRAFT:
            raise DojangError(f"contract {c.id} is {c.status}, expected draft")
        client_kp = self.keypair(c.client_alias)
        freelancer_kp = self.keypair(c.freelancer_alias)
        arbiter_kp = self.keypair(c.arbiter_alias)
        escrow_kp = Keypair.random()  # ephemeral master key: discarded after setup
        escrow_public = escrow_kp.public_key

        # Tx 1: client creates the escrow account with amount + reserve buffer.
        seq = self.horizon.sequence(c.client_address)
        env1 = ex.build_create_account_tx(self.settings, client_kp, seq, escrow_public, c.amount, c.id)
        r1 = self.horizon.submit(env1)
        c.tx["create"] = r1["hash"]

        # Tx 2: escrow adds client / freelancer / arbiter signers and 1-2-3 thresholds.
        seq = self.horizon.sequence(escrow_public)
        env2 = ex.build_signer_setup_tx(
            self.settings, escrow_kp, seq, c.client_address, c.freelancer_address, c.arbiter_address
        )
        r2 = self.horizon.submit(env2)
        c.tx["setup"] = r2["hash"]

        # Tx 3: master key weight -> 0, signed by the three holders (high threshold 3).
        seq = self.horizon.sequence(escrow_public)
        env3 = ex.build_master_lock_tx(
            self.settings, escrow_public, seq, client_kp, freelancer_kp, arbiter_kp
        )
        r3 = self.horizon.submit(env3)
        c.tx["lock"] = r3["hash"]

        # Pre-signed time-locked refund: same sequence number as any future
        # release, valid only from the deadline on. Client + freelancer sign now.
        seq = self.horizon.sequence(escrow_public)
        refund_env = ex.build_refund_tx(
            self.settings,
            escrow_public,
            seq,
            client_kp,
            c.amount,
            c.id,
            c.deadline,
            second_signer=freelancer_kp,
        )
        c.refund_xdr = refund_env.to_xdr()
        c.escrow_address = escrow_public
        c.status = STATUS_LOCKED
        self.store.touch(c)
        return c

    # ---------------------------------------------------------------- release
    def release(self, contract_id: str, by: str = "client") -> Contract:
        """Release the escrow to the freelancer before the deadline.

        by="client"  — the normal approval (client + freelancer signatures).
        by="arbiter" — dispute resolved for the freelancer (arbiter + freelancer).
        """
        c = self.store.get(contract_id)
        if c.status != STATUS_LOCKED:
            raise DojangError(f"contract {c.id} is {c.status}, expected locked")
        if by not in ("client", "arbiter"):
            raise DojangError("release must be approved by 'client' or 'arbiter'")
        now = int(time.time())
        if now >= c.deadline:
            raise DojangError("the deadline has passed — submit the pre-signed refund instead")
        approver = self.keypair(c.client_alias if by == "client" else c.arbiter_alias)
        freelancer_kp = self.keypair(c.freelancer_alias)
        seq = self.horizon.sequence(c.escrow_address)
        env = ex.build_release_tx(
            self.settings,
            c.escrow_address,
            seq,
            freelancer_kp,
            approver,
            c.amount,
            c.id,
            c.deadline,
        )
        res = self.horizon.submit(env)
        c.tx["release"] = res["hash"]
        c.status = STATUS_RELEASED
        c.released_by = by
        self.store.touch(c)
        return c

    # ----------------------------------------------------------------- refund
    def refund_prepaid(self, contract_id: str) -> Contract:
        """Submit the pre-signed refund envelope once the deadline has passed."""
        c = self.store.get(contract_id)
        if c.status != STATUS_LOCKED:
            raise DojangError(f"contract {c.id} is {c.status}, expected locked")
        if int(time.time()) < c.deadline:
            raise DojangError("not after the deadline yet — the pre-signed refund becomes valid at the deadline")
        if not c.refund_xdr:
            raise DojangError("no pre-signed refund stored for this contract")
        env = TransactionEnvelope.from_xdr(c.refund_xdr, self.settings.network_passphrase)
        try:
            res = self.horizon.submit(env)
        except HorizonError as exc:
            if exc.codes and exc.codes.get("transaction") == "tx_too_early":
                raise DojangError(
                    "the ledger close time has not reached the deadline yet — retry in a few seconds"
                ) from exc
            raise
        c.tx["refund"] = res["hash"]
        c.status = STATUS_REFUNDED
        self.store.touch(c)
        return c

    def refund_disputed(self, contract_id: str, by: str = "arbiter") -> Contract:
        """Arbiter sides with the client before the deadline: client + arbiter refund."""
        c = self.store.get(contract_id)
        if c.status != STATUS_LOCKED:
            raise DojangError(f"contract {c.id} is {c.status}, expected locked")
        if by != "arbiter":
            raise DojangError("an early refund needs the arbiter")
        client_kp = self.keypair(c.client_alias)
        arbiter_kp = self.keypair(c.arbiter_alias)
        seq = self.horizon.sequence(c.escrow_address)
        env = ex.build_escrow_payment_tx(
            self.settings,
            c.escrow_address,
            seq,
            destination=c.client_address,
            amount=c.amount,
            ref=c.id,
            kind="refund",
            min_time=0,
            max_time=0,
        )
        env.sign(client_kp)
        env.sign(arbiter_kp)
        res = self.horizon.submit(env)
        c.tx["refund"] = res["hash"]
        c.status = STATUS_REFUNDED
        self.store.touch(c)
        return c

    # ------------------------------------------------------------ work record
    def record_work(self, contract_id: str) -> Contract:
        """Freelancer writes a verifiable work record into their own account."""
        c = self.store.get(contract_id)
        if c.status != STATUS_RELEASED:
            raise DojangError(f"contract {c.id} is {c.status}, only released work can be recorded")
        if "record" in c.tx:
            raise DojangError("work record already written for this contract")
        freelancer_kp = self.keypair(c.freelancer_alias)
        date_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        entries = ex.record_entries(c.id, c.amount, c.client_address, date_utc, c.tx["release"])
        seq = self.horizon.sequence(c.freelancer_address)
        env = ex.build_record_tx(self.settings, freelancer_kp, seq, entries)
        res = self.horizon.submit(env)
        c.tx["record"] = res["hash"]
        c.record_summary = entries.summary
        self.store.touch(c)
        return c

    # ------------------------------------------------------------- read-only
    def live_status(self, contract_id: str) -> dict:
        c = self.store.get(contract_id)
        acct = self.horizon.get_account(c.escrow_address) if c.escrow_address else None
        info: dict[str, Any] = {
            "contract": c.to_dict(),
            "now": int(time.time()),
            "seconds_to_deadline": c.deadline - int(time.time()),
            "deadline_passed": int(time.time()) >= c.deadline,
            "escrow_exists": acct is not None,
        }
        if acct is not None:
            info["escrow_balance"] = acct["balances"][0]["balance"]
            info["escrow_signers"] = [(s["key"], s["weight"]) for s in acct.get("signers", [])]
            info["escrow_thresholds"] = acct.get("thresholds")
            info["escrow_master_weight"] = next(
                (s["weight"] for s in acct.get("signers", []) if s["key"] == c.escrow_address), None
            )
        return info

    def audit(self, contract_id: str) -> dict:
        """Rebuild the escrow's state from Horizon only (no trust in the local store)."""
        c = self.store.get(contract_id)
        if not c.escrow_address:
            return {"contract_id": c.id, "state": "not funded", "txs": []}
        txs = self.horizon.account_transactions(c.escrow_address, limit=100)
        events = []
        outcome = "locked" if c.escrow_address else "unknown"
        for t in txs:
            kind = "setup"
            if t.get("source_account") != c.escrow_address:
                kind = "fund"
            memo = (t.get("memo") or "")
            if memo.startswith(ex.MEMO_PREFIX + ":release"):
                outcome, kind = STATUS_RELEASED, "release"
            elif memo.startswith(ex.MEMO_PREFIX + ":refund"):
                outcome, kind = STATUS_REFUNDED, "refund"
            events.append(
                {
                    "kind": kind,
                    "hash": t["hash"],
                    "ledger": t.get("ledger"),
                    "successful": t["successful"],
                    "memo": memo,
                    "created_at": t["created_at"],
                }
            )
        return {"contract_id": c.id, "state": outcome, "escrow": c.escrow_address, "events": events}

    def verify_address(self, address: str) -> dict:
        """Read a freelancer's Dojang work records from their account and verify them."""
        acct = self.horizon.get_account(address)
        if acct is None:
            raise DojangError(f"account not found: {address}")
        data = {k: base64.b64decode(v).decode("utf-8", "replace") for k, v in acct.get("data", {}).items()}
        records = []
        for key, summary in sorted(data.items()):
            if not key.startswith(ex.MEMO_PREFIX + "/") or key.endswith("/release"):
                continue
            ref = key.split("/", 1)[1]
            rel_key = f"{key}/release"
            rel_hash = data.get(rel_key)
            entry: dict[str, Any] = {"ref": ref, "summary": summary, "release_tx": rel_hash, "verified": False}
            if rel_hash:
                tx = self.horizon.get_transaction(rel_hash)
                if tx and tx.get("successful"):
                    ops = self.horizon.get_operations(rel_hash)
                    paid = [
                        op
                        for op in ops
                        if op.get("type") == "payment"
                        and op.get("to") == address
                        and op.get("asset_type") == "native"
                    ]
                    entry["amount_paid"] = [op.get("amount") for op in paid]
                    entry["memo"] = tx.get("memo")
                    entry["verified"] = bool(paid) and (tx.get("memo") or "") == ex.memo("release", ref)
            records.append(entry)
        return {"address": address, "records": records, "count": len(records), "verified": sum(r["verified"] for r in records)}
