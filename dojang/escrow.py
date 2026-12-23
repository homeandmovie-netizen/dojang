"""Transaction builders for Dojang escrows.

Every transaction is a plain Stellar transaction built from native operations
(CreateAccount, SetOptions, Payment, ManageData). No custom Soroban contract is
deployed, so anyone can inspect and reproduce what the escrow does with
Horizon and any Stellar wallet.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal

from stellar_sdk import (
    Account,
    Asset,
    Keypair,
    Signer,
    TransactionBuilder,
    TransactionEnvelope,
)

from .config import Settings

# 2-of-3 multisig: client (1) + freelancer (1) + arbiter (1).
LOW_THRESHOLD = 1
MED_THRESHOLD = 2
HIGH_THRESHOLD = 3
SIGNER_WEIGHT = 1
# Base reserve (0.5 XLM) * (2 account entries + 3 extra signers) = 2.5 XLM,
# plus headroom for the fees of the release/refund transaction.
RESERVE_BUFFER_XLM = Decimal("5")
BASE_RESERVE_XLM = Decimal("0.5")
SETUP_TIMEOUT = 300  # seconds a setup transaction stays valid

MEMO_PREFIX = "dojang"


@dataclass(frozen=True)
class RecordEntries:
    """The two ManageData values written into a freelancer's account."""

    key: str  # data name: dojang/<ref>
    summary: str  # human readable: v1;120 XLM;c=GABC..WXYZ;2026-12-24
    release_key: str  # dojang/<ref>/release -> the release transaction hash
    release_value: str  # 64 hex characters

    def as_ops(self) -> list[tuple[str, str]]:
        return [(self.key, self.summary), (self.release_key, self.release_value)]


def fmt_amount(amount: Decimal | str | float) -> str:
    """Format an XLM amount the way Stellar expects (no trailing zeros)."""
    d = Decimal(str(amount)).normalize()
    if d <= 0:
        raise ValueError("amount must be positive")
    if d.as_tuple().exponent < -7:
        raise ValueError("Stellar supports at most 7 decimal places")
    return format(d, "f")


def starting_balance(amount: Decimal | str) -> str:
    return fmt_amount(Decimal(str(amount)) + RESERVE_BUFFER_XLM)


def memo(kind: str, ref: str) -> str:
    """Text memo (max 28 bytes): dojang:<kind>:<ref>."""
    text = f"{MEMO_PREFIX}:{kind}:{ref}"
    if len(text.encode("utf-8")) > 28:
        raise ValueError(f"memo too long: {text}")
    return text


def _xp(settings: Settings) -> str:
    return settings.network_passphrase


def build_create_account_tx(
    settings: Settings,
    client_kp: Keypair,
    client_seq: int,
    escrow_public: str,
    amount: Decimal | str,
    ref: str,
    timeout: int = SETUP_TIMEOUT,
) -> TransactionEnvelope:
    """Tx 1 — the client creates the escrow account funded with amount + buffer."""
    builder = TransactionBuilder(Account(client_kp.public_key, client_seq), _xp(settings), base_fee=settings.base_fee)
    builder.append_create_account_op(destination=escrow_public, starting_balance=starting_balance(amount))
    builder.add_time_bounds(0, int(time.time()) + timeout)
    builder.add_text_memo(memo("fund", ref))
    env = builder.build()
    env.sign(client_kp)
    return env


def build_signer_setup_tx(
    settings: Settings,
    escrow_kp: Keypair,
    escrow_seq: int,
    client_public: str,
    freelancer_public: str,
    arbiter_public: str,
    timeout: int = SETUP_TIMEOUT,
) -> TransactionEnvelope:
    """Tx 2 — the escrow account adds the three signers and sets 1/2/3 thresholds.

    Signed by the escrow's own master key only; thresholds are still 0/0/0 while
    this transaction is checked, so the op needs no weight from the new signers.
    """
    builder = TransactionBuilder(Account(escrow_kp.public_key, escrow_seq), _xp(settings), base_fee=settings.base_fee)
    for public in (client_public, freelancer_public, arbiter_public):
        builder.append_set_options_op(signer=Signer.ed25519_public_key(public, SIGNER_WEIGHT))
    builder.append_set_options_op(
        low_threshold=LOW_THRESHOLD,
        med_threshold=MED_THRESHOLD,
        high_threshold=HIGH_THRESHOLD,
    )
    builder.add_time_bounds(0, int(time.time()) + timeout)
    env = builder.build()
    env.sign(escrow_kp)
    return env


def build_master_lock_tx(
    settings: Settings,
    escrow_public: str,
    escrow_seq: int,
    client_kp: Keypair,
    freelancer_kp: Keypair,
    arbiter_kp: Keypair,
    timeout: int = SETUP_TIMEOUT,
) -> TransactionEnvelope:
    """Tx 3 — set the master key weight to 0. From here the escrow is 2-of-3 locked.

    Requires the high threshold (3), so exactly the three holders sign. Stellar
    rejects surplus signatures (tx_bad_auth_extra), which is why the escrow key
    that signed tx 2 must not sign here.
    """
    builder = TransactionBuilder(Account(escrow_public, escrow_seq), _xp(settings), base_fee=settings.base_fee)
    builder.append_set_options_op(master_weight=0)
    builder.add_time_bounds(0, int(time.time()) + timeout)
    env = builder.build()
    for kp in (client_kp, freelancer_kp, arbiter_kp):
        env.sign(kp)
    return env


def build_escrow_payment_tx(
    settings: Settings,
    escrow_public: str,
    escrow_seq: int,
    destination: str,
    amount: Decimal | str,
    ref: str,
    kind: str,
    min_time: int,
    max_time: int,
) -> TransactionEnvelope:
    """Unsigned Payment out of the escrow with a memo and time bounds.

    kind="release": valid before the deadline (max_time = deadline - 1).
    kind="refund":  valid from the deadline on (min_time = deadline).
    """
    builder = TransactionBuilder(Account(escrow_public, escrow_seq), _xp(settings), base_fee=settings.base_fee)
    builder.append_payment_op(destination=destination, asset=Asset.native(), amount=fmt_amount(amount))
    builder.add_time_bounds(min_time, max_time)
    builder.add_text_memo(memo(kind, ref))
    return builder.build()


def build_release_tx(
    settings: Settings,
    escrow_public: str,
    escrow_seq: int,
    freelancer_kp: Keypair,
    approver_kp: Keypair,
    amount: Decimal | str,
    ref: str,
    deadline: int,
) -> TransactionEnvelope:
    """Release before the deadline: freelancer + (client or arbiter) = weight 2."""
    if int(time.time()) >= deadline:
        raise ValueError("the deadline has passed — use the pre-signed refund")
    env = build_escrow_payment_tx(
        settings,
        escrow_public,
        escrow_seq,
        destination=freelancer_kp.public_key,
        amount=amount,
        ref=ref,
        kind="release",
        min_time=0,
        max_time=deadline - 1,
    )
    env.sign(approver_kp)
    env.sign(freelancer_kp)
    return env


def build_refund_tx(
    settings: Settings,
    escrow_public: str,
    escrow_seq: int,
    client_kp: Keypair,
    amount: Decimal | str,
    ref: str,
    deadline: int,
    second_signer: Keypair,
) -> TransactionEnvelope:
    """Refund that only becomes valid at the deadline (pre-signed at funding time).

    Signed by the client and the freelancer while both are cooperating; the
    client keeps the envelope and may submit it alone from the deadline on.
    `second_signer` is the freelancer in the normal flow, or the arbiter when
    the arbiter sides with the client in a dispute.
    """
    env = build_escrow_payment_tx(
        settings,
        escrow_public,
        escrow_seq,
        destination=client_kp.public_key,
        amount=amount,
        ref=ref,
        kind="refund",
        min_time=deadline,
        max_time=0,
    )
    env.sign(client_kp)
    env.sign(second_signer)
    return env


def build_record_tx(
    settings: Settings,
    freelancer_kp: Keypair,
    freelancer_seq: int,
    entries: RecordEntries,
    timeout: int = SETUP_TIMEOUT,
) -> TransactionEnvelope:
    """Write the work record into the freelancer's own account (ManageData)."""
    builder = TransactionBuilder(Account(freelancer_kp.public_key, freelancer_seq), _xp(settings), base_fee=settings.base_fee)
    for name, value in entries.as_ops():
        if len(name.encode("utf-8")) > 64:
            raise ValueError("ManageData name too long")
        if len(value.encode("utf-8")) > 64:
            raise ValueError(f"ManageData value too long ({len(value.encode())} bytes): {value}")
        builder.append_manage_data_op(data_name=name, data_value=value)
    builder.add_time_bounds(0, int(time.time()) + timeout)
    env = builder.build()
    env.sign(freelancer_kp)
    return env


def shorten_address(address: str) -> str:
    """GABC..WXYZ style short form used inside 64-byte ManageData values."""
    return f"{address[:4]}..{address[-4:]}"


def record_entries(ref: str, amount: str, client_address: str, date_utc: str, release_tx_hash: str) -> RecordEntries:
    """Build the ManageData payload for a completed milestone."""
    summary = f"v1;{amount} XLM;c={shorten_address(client_address)};{date_utc}"
    if len(summary.encode()) > 64:
        raise ValueError(f"record summary too long: {summary}")
    return RecordEntries(
        key=f"{MEMO_PREFIX}/{ref}",
        summary=summary,
        release_key=f"{MEMO_PREFIX}/{ref}/release",
        release_value=release_tx_hash,
    )
