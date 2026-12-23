"""Dojang — milestone escrow on Stellar testnet using native protocol primitives.

Dojang turns a freelance contract into a small Stellar account that neither party
controls alone:

* the escrow account is locked to a 2-of-3 multisig (client, freelancer, arbiter)
  and its master key is thrown away,
* a *pre-signed, time-locked refund* transaction is created at funding time so the
  client can always reclaim the money after the deadline, even if the freelancer
  disappears,
* a *release* transaction (before the deadline) needs the freelancer plus either
  the client or the arbiter — so a dispute has one more key to break the tie,
* after release the freelancer writes a verifiable work record to their own
  Stellar account with ManageData, pointing at the release transaction hash.
"""

__version__ = "1.0.0"
