"""Unit tests for Dojang (no network access needed).

Run:  python -m pytest -q
"""

from __future__ import annotations

import os
import stat
import time
from decimal import Decimal
from pathlib import Path

import pytest
from stellar_sdk import Keypair, StrKey

from dojang import escrow as ex
from dojang.config import Settings
from dojang.keystore import Keystore, KeystoreError
from dojang.service import Dojang, DojangError
from dojang.store import STATUS_DRAFT, Contract, Store, utc_now_iso


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        horizon_url="http://horizon.invalid",
        network_passphrase="Test SDF Network ; September 2015",
        friendbot_url="http://friendbot.invalid",
        base_fee=100000,
        explorer_url="https://stellar.expert/explorer/testnet",
        home=str(tmp_path),
    )


@pytest.fixture()
def keys():
    return Keypair.random(), Keypair.random(), Keypair.random(), Keypair.random()  # client, freelancer, arbiter, escrow


# ------------------------------------------------------------------ amounts
def test_fmt_amount():
    assert ex.fmt_amount("120") == "120"
    assert ex.fmt_amount(Decimal("120.5000000")) == "120.5"
    assert ex.fmt_amount("0.0000001") == "0.0000001"
    with pytest.raises(ValueError):
        ex.fmt_amount(0)
    with pytest.raises(ValueError):
        ex.fmt_amount("-1")
    with pytest.raises(ValueError):
        ex.fmt_amount("1.00000001")


def test_starting_balance_adds_reserve_buffer():
    assert ex.starting_balance("120") == "125"
    assert ex.starting_balance("0.5") == "5.5"


def test_memo_is_short_enough():
    m = ex.memo("release", "abcd1234")
    assert m == "dojang:release:abcd1234"
    assert len(m.encode()) <= 28
    with pytest.raises(ValueError):
        ex.memo("release", "x" * 30)


# ------------------------------------------------------------ tx: set up
def test_create_account_tx(settings, keys):
    client, _f, _a, escrow = keys
    env = ex.build_create_account_tx(settings, client, 100, escrow.public_key, "120", "abcd1234")
    tx = env.transaction
    assert tx.source.account_id == client.public_key
    assert len(env.signatures) == 1
    op = tx.operations[0]
    assert type(op).__name__ == "CreateAccount"
    assert op.destination == escrow.public_key
    assert str(op.starting_balance) in ("125", "125.0") or op.starting_balance == Decimal("125")
    assert tx.memo.memo_text == b"dojang:fund:abcd1234"


def test_signer_setup_tx(settings, keys):
    client, freelancer, arbiter, escrow = keys
    env = ex.build_signer_setup_tx(settings, escrow, 101, client.public_key, freelancer.public_key, arbiter.public_key)
    ops = env.transaction.operations
    assert [type(o).__name__ for o in ops] == ["SetOptions"] * 4
    signer_keys = [StrKey.encode_ed25519_public_key(o.signer.signer_key.signer_key) for o in ops[:3]]
    assert signer_keys == [client.public_key, freelancer.public_key, arbiter.public_key]
    assert [o.signer.weight for o in ops[:3]] == [1, 1, 1]
    assert (ops[3].low_threshold, ops[3].med_threshold, ops[3].high_threshold) == (1, 2, 3)
    assert len(env.signatures) == 1  # escrow master key only


def test_master_lock_tx(settings, keys):
    client, freelancer, arbiter, escrow = keys
    env = ex.build_master_lock_tx(settings, escrow.public_key, 102, client, freelancer, arbiter)
    op = env.transaction.operations[0]
    assert op.master_weight == 0
    assert len(env.signatures) == 3  # exactly the three holders (surplus signatures are rejected)
    assert env.transaction.source.account_id == escrow.public_key


# ------------------------------------------------------------ tx: release / refund
def test_release_tx_requires_two_signatures_and_deadline(settings, keys):
    client, freelancer, _arbiter, escrow = keys
    deadline = int(time.time()) + 3600
    env = ex.build_release_tx(settings, escrow.public_key, 103, freelancer, client, "120", "abcd1234", deadline)
    tb = env.transaction.preconditions.time_bounds
    assert tb.min_time == 0 and tb.max_time == deadline - 1
    assert env.transaction.memo.memo_text == b"dojang:release:abcd1234"
    assert len(env.signatures) == 2
    pay = env.transaction.operations[0]
    assert type(pay).__name__ == "Payment"
    assert pay.destination.account_id == freelancer.public_key
    assert pay.asset.is_native()
    assert str(pay.amount) == "120"


def test_release_rejects_past_deadline(settings, keys):
    client, freelancer, _a, escrow = keys
    with pytest.raises(ValueError):
        ex.build_release_tx(settings, escrow.public_key, 1, freelancer, client, "120", "abcd1234", int(time.time()) - 1)


def test_refund_tx_starts_at_deadline(settings, keys):
    client, freelancer, _a, escrow = keys
    deadline = int(time.time()) + 3600
    env = ex.build_refund_tx(settings, escrow.public_key, 104, client, "120", "abcd1234", deadline, second_signer=freelancer)
    tb = env.transaction.preconditions.time_bounds
    assert tb.min_time == deadline and tb.max_time == 0
    assert env.transaction.memo.memo_text == b"dojang:refund:abcd1234"
    pay = env.transaction.operations[0]
    assert pay.destination.account_id == client.public_key
    assert len(env.signatures) == 2
    # the envelope survives an XDR round trip (it is stored between sessions)
    from stellar_sdk import TransactionEnvelope

    again = TransactionEnvelope.from_xdr(env.to_xdr(), settings.network_passphrase)
    assert again.transaction.source.account_id == escrow.public_key
    assert again.transaction.preconditions.time_bounds.min_time == deadline


# ------------------------------------------------------------ work record
def test_record_entries_fit_manage_data_limits(keys):
    client, *_ = keys
    e = ex.record_entries("abcd1234", "120", client.public_key, "2026-12-24", "f" * 64)
    assert e.key == "dojang/abcd1234"
    assert e.release_key == "dojang/abcd1234/release"
    assert e.summary.startswith("v1;120 XLM;c=")
    assert e.summary.endswith(";2026-12-24")
    for name, value in e.as_ops():
        assert len(name.encode()) <= 64
        assert len(value.encode()) <= 64
    assert ".." in e.summary  # shortened client address


def test_record_tx_has_two_manage_data_ops(settings, keys):
    client, freelancer, _a, _e = keys
    entries = ex.record_entries("abcd1234", "120", client.public_key, "2026-12-24", "f" * 64)
    env = ex.build_record_tx(settings, freelancer, 9, entries)
    ops = env.transaction.operations
    assert [type(o).__name__ for o in ops] == ["ManageData", "ManageData"]
    assert ops[0].data_name == "dojang/abcd1234"
    assert ops[1].data_value == b"f" * 64
    assert len(env.signatures) == 1


def test_shorten_address():
    addr = "G" + "A" * 54 + "WXYZ"
    assert ex.shorten_address(addr) == "GAAA..WXYZ"


# ------------------------------------------------------------ keystore / store
def test_keystore_roundtrip_and_permissions(tmp_path):
    ks = Keystore(tmp_path / "keys.json")
    pub = ks.create("alice")
    assert ks.address("alice") == pub
    assert stat.S_IMODE(os.stat(tmp_path / "keys.json").st_mode) == 0o600
    with pytest.raises(KeystoreError):
        ks.create("alice")
    with pytest.raises(KeystoreError):
        ks.keypair("bob")
    again = Keystore(tmp_path / "keys.json")
    assert again.address("alice") == pub


def test_store_roundtrip(tmp_path, keys):
    client, freelancer, arbiter, _e = keys
    store = Store(tmp_path / "contracts.json")
    c = Contract(
        id="abcd1234",
        title="Landing page",
        amount="120",
        deadline=int(time.time()) + 3600,
        client_alias="client",
        freelancer_alias="freelancer",
        arbiter_alias="arbiter",
        client_address=client.public_key,
        freelancer_address=freelancer.public_key,
        arbiter_address=arbiter.public_key,
    )
    assert c.status == STATUS_DRAFT
    store.add(c)
    again = Store(tmp_path / "contracts.json").get("abcd1234")
    assert again.title == "Landing page"
    assert again.deadline_iso.endswith("Z")
    with pytest.raises(KeyError):
        Store(tmp_path / "contracts.json").get("nope")


def test_new_contract_validation(settings: Settings):
    ks = Keystore(Path(settings.home) / "keys.json")
    for alias in ("client", "freelancer", "arbiter"):
        ks.create(alias)
    dj = Dojang(settings=settings, keystore=ks, store=Store(Path(settings.home) / "contracts.json"))

    c = dj.new_contract("Landing page", "client", "freelancer", "arbiter", "120", int(time.time()) + 3600)
    assert c.amount == "120" and c.status == STATUS_DRAFT and len(c.id) == 8

    with pytest.raises(DojangError):  # same key in two roles
        dj.new_contract("Bad", "client", "client", "arbiter", "120", int(time.time()) + 3600)
    with pytest.raises(DojangError):  # past deadline
        dj.new_contract("Late", "client", "freelancer", "arbiter", "120", int(time.time()) - 5)
    with pytest.raises(DojangError):  # amount too small
        dj.new_contract("Tiny", "client", "freelancer", "arbiter", "0.1", int(time.time()) + 3600)
    with pytest.raises(DojangError):  # unknown alias
        dj.new_contract("Ghost", "client", "nobody", "arbiter", "120", int(time.time()) + 3600)


def test_release_and_record_guard_states(settings: Settings):
    ks = Keystore(Path(settings.home) / "keys.json")
    for alias in ("client", "freelancer", "arbiter"):
        ks.create(alias)
    dj = Dojang(settings=settings, keystore=ks, store=Store(Path(settings.home) / "contracts.json"))
    c = dj.new_contract("Draft", "client", "freelancer", "arbiter", "120", int(time.time()) + 3600)
    with pytest.raises(DojangError):  # cannot release before funding
        dj.release(c.id)
    with pytest.raises(DojangError):  # cannot record before release
        dj.record_work(c.id)
    with pytest.raises(DojangError):  # cannot refund before funding
        dj.refund_prepaid(c.id)
