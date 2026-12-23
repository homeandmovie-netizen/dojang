"""Flask UI tests with a temporary store and no network calls."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from dojang.config import Settings
from dojang.keystore import Keystore
from dojang.service import Dojang
from dojang.store import Store
from dojang.web import create_app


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
def client(settings, monkeypatch):
    ks = Keystore(Path(settings.home) / "keys.json")
    for alias in ("client", "freelancer", "arbiter"):
        ks.create(alias)
    dj = Dojang(settings=settings, keystore=ks, store=Store(Path(settings.home) / "contracts.json"))
    contract = dj.new_contract("Landing page", "client", "freelancer", "arbiter", "120", int(time.time()) + 3600)

    def fake_live_status(contract_id: str):
        c = dj.store.get(contract_id)
        return {
            "contract": c.to_dict(),
            "now": int(time.time()),
            "seconds_to_deadline": 3600,
            "deadline_passed": False,
            "escrow_exists": False,
        }

    monkeypatch.setattr(dj, "live_status", fake_live_status)
    app = create_app(dj)
    app.config["TESTING"] = True
    return app.test_client(), contract.id


def test_index_lists_contract(client):
    web, cid = client
    r = web.get("/")
    assert r.status_code == 200
    assert b"Landing page" in r.data
    assert b"draft" in r.data


def test_contract_page_shows_fund_form_for_draft(client):
    web, cid = client
    r = web.get(f"/contract/{cid}")
    assert r.status_code == 200
    assert b"Fund" in r.data and b"draft" in r.data


def test_verify_form_renders_and_api_contracts(client):
    web, cid = client
    assert web.get("/verify").status_code == 200
    r = web.get("/api/contracts")
    assert r.status_code == 200
    assert r.get_json()[0]["id"] == cid
    r = web.get(f"/api/contract/{cid}")
    assert r.status_code == 200 and r.get_json()["contract"]["id"] == cid
    assert web.get("/contract/doesnotexist").status_code == 404
