# Dojang — architecture and design notes

## 1. The problem in one paragraph

A freelancer's invoice is a promise. If the client pays first, the client carries the risk; if the
freelancer delivers first, the freelancer carries it. Platforms solve this by holding the money —
and taking a cut, an account, and a rulebook. Stellar already ships the two primitives an escrow
needs: **multi-signature accounts with thresholds** and **transactions with time bounds**. Dojang
composes them so that the "escrow company" is an account with no master key, and the "contract"
is a pair of transactions that can each succeed only once.

## 2. State machine

```
        new_contract (draft)
                │ fund_contract
                │   Tx1 client → create escrow account, starting balance = amount + 5 XLM
                │   Tx2 escrow → add signers client/freelancer/arbiter (w=1), thresholds 1/2/3
                │   Tx3 escrow → master_weight = 0  (signed by the three holders, exactly 3 sigs)
                │   pre-store refund envelope (client + freelancer, minTime = deadline)
                ▼
             locked ──────────── release(by=client) ──────────▶ released ── record_work ──▶ released + record
                │       (freelancer + client,  maxTime = deadline-1)
                │
                ├─────────── release(by=arbiter) ─────────▶ released
                │       (freelancer + arbiter, maxTime = deadline-1)
                │
                ├─────────── refund_disputed ─────────────▶ refunded
                │       (client + arbiter, before the deadline)
                │
                └─────────── refund_prepaid (after deadline) ─▶ refunded
                        (submit the stored envelope; no cooperation needed)
```

## 3. The sequence-number trick

After Tx3 the escrow's sequence number is `S`. Both the release transaction and the pre-signed
refund are built against `Account(escrow, S)` — so both carry sequence `S + 1`. Stellar consumes
exactly one transaction per sequence number, therefore:

* if the release is submitted, the refund envelope becomes permanently invalid (`tx_bad_seq`);
* if the refund is submitted after the deadline, any later release is invalid;
* if nobody does anything, the money sits in a 2-of-3 account — no single party can move it.

Time bounds give each of the two transactions its window: release `0 .. deadline-1`, refund
`deadline .. ∞`. Stellar validates bounds against the **ledger close time**, which can trail the
wall clock by a few seconds — the demo and the service handle `tx_too_early` by retrying shortly.

## 4. Why 2-of-3 with an arbiter

A plain 2-of-2 (client + freelancer) has a deadlock: if the client refuses to sign, the freelancer
waits for the deadline and gets nothing paid. With a third key:

| Situation | Who signs | Result |
|---|---|---|
| Normal delivery | freelancer + client | release to freelancer |
| Client disappears / refuses, arbiter finds for freelancer | freelancer + arbiter | release to freelancer |
| Arbiter finds for client | client + arbiter | refund |
| Nobody agrees; deadline passes | client alone submits the pre-signed refund | refund |
| A key is lost | the other two still form a majority (except for changing signers, which needs all three) | contract continues |

The arbiter can never move money alone: any payment needs two keys. The design intentionally
requires **all three** signatures (high threshold = 3) to change signers or thresholds, so no
pair can quietly replace the third key.

## 5. Setup transactions and Stellar's signature rules

* Tx1 (source = client): `CreateAccount`.
* Tx2 (source = escrow, signed by the escrow master key only): three `SetOptions` ops adding the
  signers plus one setting thresholds 1/2/3. At validation the account's thresholds are still
  0/0/0, so the new signers must **not** sign — Stellar rejects surplus signatures
  (`tx_bad_auth_extra`), which we hit while building this and documented here.
* Tx3 (source = escrow): `SetOptions` master_weight = 0. The high threshold (3) applies, and
  exactly the three holders sign. After this the escrow's own key is discarded by Dojang.

## 6. Work record (ManageData)

After a release, the freelancer's own account receives two data entries:

| key (≤64 bytes) | value (≤64 bytes) | example |
|---|---|---|
| `dojang/<ref>` | `v1;<amount> XLM;c=<client short>;<UTC date>` | `v1;120 XLM;c=GA5O..ADRN;2026-12-23` |
| `dojang/<ref>/release` | the 64-hex release transaction hash | `e0e69ba7…6d9f` |

`verify_address()` reads the account data from Horizon, fetches the stored release transaction,
checks it succeeded, that its memo is `dojang:release:<ref>`, and that its operations contain a
native payment to this address; the paid amount is returned with the record. A client (or a bank,
or a visa officer) can repeat the same check without Dojang's database — which is why the record
lives in the freelancer's account, not in ours.

## 7. Code map

| Module | Responsibility | Network? |
|---|---|---|
| `config.py` | env-driven settings (horizon, passphrase, friendbot, base fee, home dir) | – |
| `horizon.py` | requests-based Horizon client: accounts, submit, tx, operations | yes |
| `escrow.py` | pure transaction builders + amount/memo/record helpers | no |
| `service.py` | `Dojang` — lifecycle, guards, `live_status`, `audit`, `verify_address` | yes |
| `store.py` | JSON registry of contracts (`draft/locked/released/refunded` + tx hashes) | – |
| `keystore.py` | demo-only local key store (0600) | – |
| `cli.py` | argparse CLI (`python -m dojang …`) | – |
| `web.py` | Flask UI + JSON API | – |

Tests (`tests/test_unit.py`) import only the builders and the service guards and make **no network
calls**; the real-network behaviour is exercised by `scripts/demo_testnet.py`, whose output is
frozen in `docs/DEMO.md` and `docs/demo_run.json`.

## 8. Alternatives considered

| Approach | Why not (for this hackathon) |
|---|---|
| Soroban escrow contract | More flexible (arbitrary rules, USDC callbacks, events), but needs a Rust toolchain + contract audit story, and the same job is doable with audited protocol primitives. Dojang's contribution is showing the *native* path is enough for the common case. |
| Claimable balances with time predicates | Claimable balances cannot require a third party's signature in the claim predicate (predicates only combine time and boolean logic), so "approval by client" is not expressible; a 2-of-2 release is not possible either. |
| Custodial platform escrow (like existing services) | That is the thing we are trying to avoid: an account, a fee, and a database that can disagree with the chain. |
| 2-of-2 multisig only | Deadlocks when the client refuses; no dispute path. |

## 9. What a production version would add

1. Wallet signing (Freighter/Varial) so no key ever touches the server — builders already return
   unsigned envelopes; the web UI would hand them to the wallet.
2. USDC (or any asset) support: one extra `ChangeTrust` + a trustline reserve.
3. Multi-milestone contracts: one escrow account per milestone, grouped under a project id.
4. Arbiter registry / reputation, built from the on-chain work records.
5. Notifications (email/webhook) when a contract is funded or about to expire.
