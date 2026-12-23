"""A deliberately tiny local keystore for the demo.

It stores Stellar secret seeds in a JSON file with 0600 permissions. This is
fine for a local testnet demo — it is **not** a wallet: real users sign with
their own wallet (Freighter/Varial/Lobstr) and the app never sees a secret.
See docs/SECURITY.md.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from stellar_sdk import Keypair


class KeystoreError(Exception):
    pass


class Keystore:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self._secrets: dict[str, str] = {}
        if self.path.exists():
            self._secrets = json.loads(self.path.read_text(encoding="utf-8"))

    @classmethod
    def in_home(cls, home: str) -> "Keystore":
        return cls(Path(home) / "keys.json")

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self._secrets, fh, indent=2, sort_keys=True)
        try:
            os.chmod(self.path, 0o600)
        except OSError:  # pragma: no cover - exotic filesystems
            pass

    # --- mutation ---------------------------------------------------------
    def create(self, alias: str) -> str:
        alias = alias.strip()
        if not alias:
            raise KeystoreError("alias must not be empty")
        if alias in self._secrets:
            raise KeystoreError(f"alias already exists: {alias}")
        kp = Keypair.random()
        self._secrets[alias] = kp.secret
        self.save()
        return kp.public_key

    def import_secret(self, alias: str, secret: str) -> str:
        kp = Keypair.from_secret(secret)
        self._secrets[alias] = secret
        self.save()
        return kp.public_key

    # --- reads ------------------------------------------------------------
    def aliases(self) -> list[str]:
        return sorted(self._secrets)

    def has(self, alias: str) -> bool:
        return alias in self._secrets

    def keypair(self, alias: str) -> Keypair:
        if alias not in self._secrets:
            raise KeystoreError(f"unknown alias: {alias} (have: {', '.join(self.aliases()) or 'none'})")
        return Keypair.from_secret(self._secrets[alias])

    def address(self, alias: str) -> str:
        return self.keypair(alias).public_key
