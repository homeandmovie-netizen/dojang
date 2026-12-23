"""Minimal Horizon REST client (requests only, so the dependency tree stays small)."""

from __future__ import annotations

from typing import Any

import requests
from stellar_sdk import TransactionEnvelope

from .config import Settings


class HorizonError(Exception):
    """Horizon rejected a request or a transaction."""

    def __init__(self, message: str, status: int | None = None, codes: Any = None):
        super().__init__(message)
        self.status = status
        self.codes = codes


class Horizon:
    def __init__(self, settings: Settings, timeout: int = 30):
        self.url = settings.horizon_url.rstrip("/")
        self.settings = settings
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})

    # --- accounts ---------------------------------------------------------
    def get_account(self, address: str) -> dict | None:
        r = self.session.get(f"{self.url}/accounts/{address}", timeout=self.timeout)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise HorizonError(f"GET account failed: {r.status_code} {r.text[:200]}", r.status_code)
        return r.json()

    def sequence(self, address: str) -> int:
        acct = self.get_account(address)
        if acct is None:
            raise HorizonError(f"account not found on {self.url}: {address}", 404)
        return int(acct["sequence"])

    def balances(self, address: str) -> dict | None:
        acct = self.get_account(address)
        if acct is None:
            return None
        return {b.get("asset_code", "XLM") if b["asset_type"] != "native" else "XLM": b["balance"] for b in acct["balances"]}

    # --- transactions -----------------------------------------------------
    def submit(self, envelope: TransactionEnvelope) -> dict:
        r = self.session.post(
            f"{self.url}/transactions",
            data={"tx": envelope.to_xdr()},
            timeout=self.timeout,
        )
        try:
            body = r.json()
        except ValueError:  # pragma: no cover
            body = {"detail": r.text[:500]}
        if r.status_code != 200:
            codes = body.get("extras", {}).get("result_codes") if isinstance(body, dict) else None
            raise HorizonError(
                f"transaction failed ({r.status_code}): {codes or body.get('detail', body)}",
                r.status_code,
                codes,
            )
        return body

    def get_transaction(self, tx_hash: str) -> dict | None:
        r = self.session.get(f"{self.url}/transactions/{tx_hash}", timeout=self.timeout)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise HorizonError(f"GET transaction failed: {r.status_code}", r.status_code)
        return r.json()

    def get_operations(self, tx_hash: str) -> list[dict]:
        r = self.session.get(
            f"{self.url}/transactions/{tx_hash}/operations",
            params={"limit": 200},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            raise HorizonError(f"GET operations failed: {r.status_code}", r.status_code)
        return r.json().get("_embedded", {}).get("records", [])

    def account_transactions(self, address: str, limit: int = 100) -> list[dict]:
        r = self.session.get(
            f"{self.url}/accounts/{address}/transactions",
            params={"order": "asc", "limit": limit},
            timeout=self.timeout,
        )
        if r.status_code == 404:
            return []
        if r.status_code != 200:
            raise HorizonError(f"GET account transactions failed: {r.status_code}", r.status_code)
        return r.json().get("_embedded", {}).get("records", [])

    # --- testnet only -----------------------------------------------------
    def fund_with_friendbot(self, address: str) -> dict:
        r = self.session.get(self.settings.friendbot_url, params={"addr": address}, timeout=self.timeout)
        if r.status_code != 200:
            raise HorizonError(f"friendbot failed: {r.status_code} {r.text[:200]}", r.status_code)
        return r.json()
