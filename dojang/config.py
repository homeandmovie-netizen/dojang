"""Network configuration (Stellar testnet by default, overridable with env vars)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from stellar_sdk import Network


@dataclass(frozen=True)
class Settings:
    horizon_url: str
    network_passphrase: str
    friendbot_url: str
    base_fee: int
    explorer_url: str
    home: str

    @property
    def is_testnet(self) -> bool:
        return self.network_passphrase == Network.TESTNET_NETWORK_PASSPHRASE


def load_settings() -> Settings:
    """Read settings from the environment (DOJANG_*), with testnet defaults."""
    return Settings(
        horizon_url=os.environ.get("DOJANG_HORIZON", "https://horizon-testnet.stellar.org"),
        network_passphrase=os.environ.get("DOJANG_PASSPHRASE", Network.TESTNET_NETWORK_PASSPHRASE),
        friendbot_url=os.environ.get("DOJANG_FRIENDBOT", "https://friendbot.stellar.org"),
        base_fee=int(os.environ.get("DOJANG_BASE_FEE", "100000")),  # 0.01 XLM / op
        explorer_url=os.environ.get("DOJANG_EXPLORER", "https://stellar.expert/explorer/testnet"),
        home=os.environ.get("DOJANG_HOME", os.path.join(os.getcwd(), ".dojang")),
    )


def explorer_tx(settings: Settings, tx_hash: str) -> str:
    return f"{settings.explorer_url}/tx/{tx_hash}"


def explorer_account(settings: Settings, address: str) -> str:
    return f"{settings.explorer_url}/account/{address}"
