# Dojang (도장) — milestone escrow for freelancers, settled with native Stellar primitives

> "Money locked on Stellar. Released when you both seal it."
>
> **Stellar Hacks: Full Orbit** entry · Stellar **testnet** · Python · no custom Soroban contract · no custodian.

A Korean freelancer takes a project from a client. The client promises to pay on delivery; the
freelancer is afraid of not being paid; the client is afraid of paying first. Dojang turns that
promise into a **small Stellar account nobody controls alone**: the client locks the milestone in
it, and the money can only leave with two of three keys — or through a **pre-signed, time-locked
refund** the client holds from day one. When the work is paid, the freelancer writes a
**verifiable work record** into their own Stellar account, so their track record lives on-chain
instead of inside a platform's database.

**Who it is for**: Korean freelance designers, developers, writers and translators who invoice
clients (often overseas or on platforms that take a 10% cut) and want the money visibly locked
before they start — without handing the funds to an escrow company. (Korea has ~500k+ active
freelancers; "외주비 미수" — unpaid invoices — is a recurring complaint.)

---

## What actually happens (and what is on chain)

```
            client                 escrow account (2-of-3)                 freelancer
              │  Tx1 create + fund   │                                       │
              ├──────────────────────▶  balance = amount + 5 XLM            │
              │  Tx2 add 3 signers   │                                       │
              │      thresholds 1/2/3│                                       │
              │  Tx3 master weight 0 │  master key discarded                 │
              │  pre-sign REFUND     │  minTime = deadline  (valid only      │
              │  (client+freelancer) │  from the deadline on, stored XDR)     │
              │                      │                                       │
   before deadline:  approve → Tx4: release (freelancer + client, med=2) ───▶ +amount XLM
   before deadline:  dispute → Tx4': release (freelancer + arbiter)  ───────▶ +amount XLM
   before deadline:  dispute → Tx4'': refund  (client + arbiter)     ───────▶ back to client
   after deadline:   anyone submits the pre-signed refund envelope   ───────▶ back to client
              │                      │                                       │
              │                      │           Tx5 ManageData (2 entries)  │ record_work
              │                      │                                       │ dojang/<ref>      = "v1;120 XLM;c=GABC..WXYZ;2026-12-23"
              │                      │                                       │ dojang/<ref>/release = <64-hex release tx hash>
```

Everything is a **native Stellar operation** — `CreateAccount`, `SetOptions` (signers + thresholds),
`Payment` with **time bounds** and a text memo, `ManageData`. No Soroban contract was deployed, so
the escrow's rules are enforced by Stellar itself and can be read with any wallet or Horizon call.

| Primitive | How Dojang uses it |
|---|---|
| Multisig thresholds | Escrow account: master weight **0**, signers client=1, freelancer=1, arbiter=1, thresholds low/med/high = **1/2/3**. Any payment needs 2 signatures; changing signers needs all 3. |
| Time bounds | `release` is valid only while `maxTime ≤ deadline-1`; `refund` only from `minTime = deadline`. |
| Same sequence number | Both the release and the pre-signed refund are built with the escrow's next sequence number, so **exactly one** of them can ever succeed. |
| Pre-signed transaction | At funding time the client + freelancer sign the refund envelope together; the client keeps it. If the freelancer vanishes, the client still gets the money back after the deadline. |
| Text memo | `dojang:fund:<ref>`, `dojang:release:<ref>`, `dojang:refund:<ref>` make the escrow's history self-describing on Horizon. |
| ManageData | The freelancer's own account stores a compact work record plus the release transaction hash — a portable, verifiable proof of paid work. |

## Proof: a real testnet run (2026-12-23 16:15–16:17 UTC)

Full log with every transaction: [`docs/DEMO.md`](docs/DEMO.md) · machine-readable: [`docs/demo_run.json`](docs/demo_run.json).
Reproduce with `python scripts/demo_testnet.py` (creates fresh keys via friendbot and runs A, C, B below).

| # | Contract | Amount | Outcome | Key transaction |
|---|---|---|---|---|
| A | "Landing page redesign" | 120 XLM | released by client → work record written | release `e0e69ba74c17a15c87fcf2026fb87eec8fe50d39fe752379f1d96cc52c436d9f` |
| C | "REST API integration" (dispute: client refuses, arbiter sides with freelancer) | 50 XLM | released by **arbiter** → work record written | release `3b37fd5af409b539a741b30563520f41f7575b99b3a0a71a489688f1e67c725a` |
| B | "Logo animation" (missed deadline) | 80 XLM | **pre-signed refund** submitted after the deadline | refund `58a3b2fb8e9098f6b0e1da83116c5189d95674864baa70b55154fc43921e7761` |

Explorer: `https://stellar.expert/explorer/testnet/tx/<hash>`.
Verification result for the demo freelancer: **2 of 2 work records verified on chain**
(`v1;120 XLM;c=GA5O..ADRN;2026-12-23`, `v1;50 XLM;c=GA5O..ADRN;2026-12-23`).

Why the arbiter path matters: when the client simply refuses to sign a release, the freelancer is
not stuck — they ask the arbiter to review the work. The arbiter's key alone cannot steal the money
(it still needs the freelancer or the client), but arbiter + freelancer releases the escrow, and
arbiter + client refunds it. The pre-signed refund stays as the ultimate backstop after the deadline.

## Try it

Requirements: Python 3.10+, internet access to Stellar **testnet** Horizon.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# 1) one-shot end-to-end demo with real testnet transactions (~90 seconds)
python scripts/demo_testnet.py --home .dojang

# 2) tests (19 tests: unit + web UI, no network) — transaction builders, state guards, Flask pages
python -m pytest -q

# 3) local web UI on top of the demo state
DOJANG_HOME=.dojang python -m dojang web --port 8765
#   → http://127.0.0.1:8765            dashboard of contracts
#   → http://127.0.0.1:8765/verify     paste a freelancer address → verified work record
```

### CLI walkthrough (same flow, step by step)

```bash
python -m dojang keys new client          # 3 testnet keypairs, funded by friendbot
python -m dojang keys new freelancer
python -m dojang keys new arbiter

python -m dojang contract new --title "Landing page redesign" \
    --client client --freelancer freelancer --arbiter arbiter \
    --amount 120 --deadline in:3600

python -m dojang contract fund <id>            # 3 txs: create → signers/thresholds → master weight 0 (+ pre-signed refund stored)
python -m dojang contract release <id> --by client     # freelancer + client release before the deadline
#   or: --by arbiter  (dispute resolved for the freelancer)
#   before deadline, arbiter + client:  python -m dojang contract refund <id> --disputed
#   after the deadline:                 python -m dojang contract refund <id>

python -m dojang contract record <id>          # freelancer writes the ManageData work record
python -m dojang verify <freelancer-address>   # follow the record → release tx → confirmed payment
python -m dojang contract audit <id>           # rebuild state from Horizon only (ignores the local store)
python -m dojang contract status <id>          # live escrow balance / signers / thresholds
```

Everything the CLI prints includes the transaction hash and its stellar.expert link.

### HTTP API (served by the web UI)

| Method | Path | Returns |
|---|---|---|
| GET | `/api/contracts` | all local contracts |
| GET | `/api/contract/<id>` | live status: escrow balance, signers, thresholds, deadline |
| GET | `/api/verify/<address>` | verified work records for a freelancer address |

## Repository layout

```
dojang/
  config.py     network + env settings (testnet by default)
  horizon.py    thin Horizon REST client (requests)
  escrow.py     transaction builders: create / signer setup / lock / release / refund / record
  service.py    lifecycle: new_contract → fund → release | refund → record_work → verify / audit
  keystore.py   tiny local keystore for the demo (0600 JSON; not a wallet)
  store.py      local contract registry (JSON)
  cli.py        python -m dojang …
  web.py        Flask UI + JSON API (templates/ in dojang/templates)
scripts/demo_testnet.py   end-to-end testnet demo (A happy path, C dispute, B refund)
tests/                    19 tests (unit + web UI, no network)
docs/DEMO.md              every transaction of the recorded testnet run
docs/ARCHITECTURE.md      design, state machine, sequence-number trick, alternatives considered
docs/SECURITY.md          threat model, what is and isn't protected, honest limitations
```

## Honest status (what is finished / what is mocked / what is next)

Finished and verified on testnet: funding, multisig lock, release (client or arbiter), pre-signed
refund after the deadline, early arbiter+client refund code path, ManageData work record,
record verification against Horizon, chain-only audit, CLI, Flask UI, unit tests, demo script.

Mocked / demo-grade, stated plainly:

- **Signing**: the local demo keystore holds the three keys so one machine can play all roles. A
  real deployment has each party sign with their own wallet (Freighter/Varial/Lobstr) — the
  transaction builders already return unsigned envelopes for exactly that, and the pre-signed
  refund flow is designed to be signed by two separate devices.
- **Assets**: XLM only. USDC (any Stellar asset) would add one trustline sub-entry on the escrow
  account at funding time; not implemented yet.
- **Dispute policy**: the arbiter is a single key chosen when the contract is created. Who should
  arbitrate (a platform, a guild, a 2-of-3 panel) is a product question, not solved here.
- **The release time bound** is checked against the ledger close time, so a pre-signed refund may
  need one retry a few seconds after the deadline (the demo script retries automatically).

Next: wallet-signing front end (no local keystore), USDC support, a reflector-fed "fair fee" hint,
and a small directory of verified freelancers built from the on-chain records.

## License

MIT — see [LICENSE](LICENSE).
