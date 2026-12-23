# Dojang — security notes and honest limitations

## What protects the money

| Threat | Mitigation |
|---|---|
| One party runs off with the escrow | Escrow account master weight is 0; every payment needs two of the three holder signatures (medium threshold 2). |
| Client refuses to approve after delivery | Freelancer asks the arbiter (arbiter + freelancer = 2). If the arbiter does not answer, the freelancer has no unilateral path — see "Known limits". |
| Freelancer disappears after funding | Client submits the pre-signed refund once the deadline passes; no cooperation required. |
| Double spend between release and refund | Both transactions carry the escrow's next sequence number — only one can execute. |
| Signer swap by two colluding parties | Changing signers/thresholds needs the high threshold (3) — all three keys. |
| Replay of a release after the deadline | Release carries `maxTime = deadline - 1`. |
| Fake "work record" written without payment | `verify_address` follows the stored release transaction on Horizon and confirms a native payment to the address with the matching memo. A forged record without a matching payment shows `verified: false`. |
| Secrets in the repository | `.gitignore` excludes `.dojang/`; the demo keystore is written with 0600 and never committed. Tests use random keys only. |

## Known limits (read before trusting it with real money)

1. **Demo keystore.** In the demo all three keys live in one local file so one machine can play
   every role. That is fine for testnet; it is not how a user would run it. A real deployment
   must have each party sign on their own device.
2. **The arbiter is a single key.** A dishonest arbiter colluding with the client can refund; with
   the freelancer, release. Dojang makes the arbiter explicit in the contract, but who the arbiter
   is, and how they are held accountable, is a governance choice left to the users/platform.
3. **Freelancer with no arbiter reply.** If the client refuses and the arbiter is silent, the
   freelancer cannot force a payment before the deadline. The remedy is the arbiter; the deadline
   only protects the client.
4. **Fees and reserves.** The escrow account holds `amount + 5 XLM`; the base reserve for 3 extra
   signers is 2.5 XLM and fees are ~0.01 XLM per operation. After release/refund the leftover
   (~2.5 XLM minus fees) stays in the escrow account with no key able to spend it — a small,
   permanent donation to the network unless a future version adds a sweep signed by two parties
   (it could be added as a second operation in the release/refund transaction).
5. **Pre-signed refund visibility.** The refund envelope is signed at funding time and stored by
   the client (and in this demo, in the local store as XDR — it contains no secrets, only
   signatures that are already bound to one transaction, one sequence number and `minTime`). It
   cannot be reused for anything else.
6. **Time bounds vs wall clock.** Stellar evaluates time bounds against the ledger close time.
   Expect the refund to become valid a few seconds after the wall-clock deadline; the service
   returns a clear message and the demo retries.
7. **XLM only.** No trustline/USDC support in this version.
8. **Not audited.** This is hackathon software. The primitives it relies on are Stellar's own and
   well understood, but the code here has not been reviewed by a third party.

## Operational notes

- Network, Horizon URL, passphrase, friendbot and base fee are read from `DOJANG_*` environment
  variables; the defaults are Stellar **testnet**. Pointing it at mainnet (`DOJANG_PASSPHRASE` =
  `Public Global Stellar Network ; September 2015`, `DOJANG_HORIZON=https://horizon.stellar.org`)
  would work technically but has not been tested and is not advised.
- All transactions set a time bound and use `base_fee` 100,000 stroops (0.01 XLM) per operation so
  setup is not stuck behind surge pricing on testnet.
