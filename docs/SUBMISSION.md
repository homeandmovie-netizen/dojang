# DoraHacks BUIDL — submission copy (Stellar Hacks: Full Orbit)

## Name
Dojang (도장) — milestone escrow for freelancers on Stellar

## One-line pitch
Money locked in a 2-of-3 Stellar account, released when both sides seal it — and a verifiable work record written to the freelancer's own account.

## Category / tags
Payments · Escrow · Stablecoins/Freelance economy · Developer tooling (Python SDK + CLI + web UI) · AI Agents (API-first)

## Short description (150 chars)
Native-Stellar freelance escrow: 2-of-3 multisig + pre-signed time-locked refund + on-chain work records. No custom contract, no custodian.

## Full description (markdown for DoraHacks)

### What it is
Dojang (도장, "seal/stamp") is a milestone escrow for freelancers that uses **only Stellar's native protocol primitives** — multisig thresholds, time-bounded transactions, pre-signed transactions, text memos and ManageData. No Soroban contract, no custodian, no platform database in the trust path.

### Who it is for
Korean freelance designers, developers, writers and translators who invoice clients and want the money visibly locked before they start — without handing it to an escrow company that takes a cut. Korea has a large freelance workforce and "외주비 미수" (unpaid invoice) is a familiar complaint; cross-border clients make it worse.

### How it works
1. **Fund** — the client creates the escrow account with `amount + 5 XLM` (Tx1), the escrow adds the three signers (client, freelancer, arbiter) and sets thresholds 1/2/3 (Tx2), then the master key weight is set to 0 and the escrow key is discarded (Tx3). At the same time client + freelancer **pre-sign a refund** that is valid only from the deadline on.
2. **Release** — before the deadline a payment needs 2 of 3 signatures: freelancer + client (normal approval) or freelancer + arbiter (dispute decided for the freelancer).
3. **Refund** — after the deadline the client alone submits the stored pre-signed refund; arbiter + client can also refund before the deadline.
   Both release and refund are built with the escrow's next sequence number, so **exactly one** can ever execute.
4. **Work record** — after a release, the freelancer writes two ManageData entries into their *own* account: `dojang/<ref>` = `v1;120 XLM;c=GA5O..ADRN;2026-12-23` and `dojang/<ref>/release` = the release transaction hash. `verify` reads the account data, fetches the release tx from Horizon and confirms the payment.

### What is working (verified on testnet, 2026-12-23 16:15–16:17 UTC)
Real testnet run, three contracts, all transactions linked in the repo (`docs/DEMO.md`):

| Case | Contract | Amount | Outcome | Tx |
|---|---|---|---|---|
| A happy path | `9b4f65b6` | 120 XLM | fund → client approves → release → record written | release `e0e69ba74c17a15c87fcf2026fb87eec8fe50d39fe752379f1d96cc52c436d9f` |
| C dispute | `779db8ab` | 50 XLM | client refuses → **arbiter** sides with freelancer → release → record | release `3b37fd5af409b539a741b30563520f41f7575b99b3a0a71a489688f1e67c725a` |
| B timeout | `f1c6fe0b` | 80 XLM | deadline passes → **pre-signed refund** submitted | refund `58a3b2fb8e9098f6b0e1da83116c5189d95674864baa70b55154fc43921e7761` |

- Escrow account after lock (Horizon): master weight **0**, signers client/freelancer/arbiter weight 1, thresholds **1/2/3**, balance amount+5 XLM.
- Work-record verification: **2 of 2** records verified for the demo freelancer address (`GDAI55A2…6M6GM`).
- `contract audit <id>` rebuilds the state from Horizon only (ignores the local store).
- 19 unit tests (`pytest -q`), 0 network calls; `scripts/demo_testnet.py` reproduces the whole run from fresh friendbot keys in ~90 s.

### Tech
Python 3.12 · `stellar-sdk` 17.1 (transaction builders, XDR) · requests-based Horizon client · Flask UI + JSON API · JSON local store. No custom contract, no external service.

### Repo layout
`dojang/escrow.py` (tx builders) · `dojang/service.py` (lifecycle, verify, audit) · `dojang/horizon.py` · `dojang/cli.py` · `dojang/web.py` · `scripts/demo_testnet.py` · `tests/` · `docs/` (DEMO, ARCHITECTURE, SECURITY).

### Honest notes
- The demo keystore holds the three keys locally so one machine can play all roles; a production UI would have each party sign with Freighter/Varial (builders already return unsigned envelopes).
- XLM only in this version (USDC needs one trustline sub-entry).
- The arbiter is a single key chosen by the parties; the contract makes that choice explicit.
- After release/refund ~2.5 XLM of reserve stays in the escrow account (documented in docs/SECURITY.md).

### Links
- GitHub: https://github.com/homeandmovie-netizen/dojang
- Recorded testnet run: docs/DEMO.md · docs/demo_run.json

## Team
Hyobin Yoon — solo builder, Seoul, South Korea (@hyobin-yoon on DoraHacks)
