"""Local contract registry (JSON file under DOJANG_HOME)."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATUS_DRAFT = "draft"
STATUS_LOCKED = "locked"
STATUS_RELEASED = "released"
STATUS_REFUNDED = "refunded"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class Contract:
    id: str
    title: str
    amount: str
    deadline: int
    client_alias: str
    freelancer_alias: str
    arbiter_alias: str
    client_address: str
    freelancer_address: str
    arbiter_address: str
    status: str = STATUS_DRAFT
    escrow_address: str | None = None
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    tx: dict[str, Any] = field(default_factory=dict)  # create/setup/lock/release/refund/record hashes
    refund_xdr: str | None = None  # pre-signed, time-locked refund envelope
    released_by: str | None = None
    record_summary: str | None = None

    @property
    def deadline_iso(self) -> str:
        return datetime.fromtimestamp(self.deadline, tz=timezone.utc).isoformat().replace("+00:00", "Z")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["deadline_iso"] = self.deadline_iso
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Contract":
        d = dict(d)
        d.pop("deadline_iso", None)
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})


class Store:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self._contracts: dict[str, Contract] = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._contracts = {cid: Contract.from_dict(c) for cid, c in raw.items()}

    @classmethod
    def in_home(cls, home: str) -> "Store":
        return cls(Path(home) / "contracts.json")

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({cid: c.to_dict() for cid, c in self._contracts.items()}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def new_id(self) -> str:
        while True:
            cid = secrets.token_hex(4)
            if cid not in self._contracts:
                return cid

    def add(self, contract: Contract) -> None:
        self._contracts[contract.id] = contract
        self.save()

    def get(self, contract_id: str) -> Contract:
        if contract_id not in self._contracts:
            raise KeyError(f"unknown contract: {contract_id}")
        return self._contracts[contract_id]

    def all(self) -> list[Contract]:
        return sorted(self._contracts.values(), key=lambda c: c.created_at, reverse=True)

    def touch(self, contract: Contract) -> None:
        contract.updated_at = utc_now_iso()
        self.save()
