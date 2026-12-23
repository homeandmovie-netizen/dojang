# Dojang — recorded testnet run (Stellar Hacks: Full Orbit evidence)

- Network: Stellar **testnet** (`Test SDF Network ; September 2015`)
- Run window: 2026-12-23 16:15:37 UTC → 2026-12-23 16:17:09 UTC
- Explorer: `https://stellar.expert/explorer/testnet/tx/<hash>`
- Reproduce: `python scripts/demo_testnet.py --home .dojang` (fresh keys via friendbot)

## Demo keys (testnet only, public addresses)

| role | address |
|---|---|
| client | `GA5OQYIQRJF6QA2DOFLGKB7XW4EMDC7HC5PYEQ7IK4EZKRVMTT5JADRN` |
| freelancer | `GDAI55A2WSERZLIPRGJMBF6XA2MNP6GAJQGZB4PPLYFQ2BG66NZ6M6GM` |
| arbiter | `GD5GXWEAQSYMXLKX6KVEY5GTXYCELOUFQNOPP4ALWZZO5A4SA6IATAZ5` |

## A · happy path — fund → client approves → release → work record

- contract id: `9b4f65b6` · amount 120 XLM · deadline 2026-12-23T17:15:49Z · status **released** · escrow `GBRNLIT5OF5QJMIXJL3VQYHCTZRAKUH6YMCEGHKPP4DHKLCJLQRBAONM`

| step | tx hash |
|---|---|
| create | `aa8d1d233fde2c880c55fc7e1425e69d107628f684f714e5d63efcf83bce740a` |
| setup | `39d530368fc2e839baa493225a6c024086a2325d8cd44d926bc2c307d7d94e48` |
| lock | `f16a5d684e103a5064daa63a73888b39a405495ca7928fa66e195a1ac4fbdef9` |
| release | `e0e69ba74c17a15c87fcf2026fb87eec8fe50d39fe752379f1d96cc52c436d9f` |
| record | `d90608115859b92daadb797366c28cc0e7b6de366d3863fee1da1e0044b12c16` |

## C · dispute — client refuses, arbiter sides with the freelancer → release → work record

- contract id: `779db8ab` · amount 50 XLM · deadline 2026-12-23T17:16:14Z · status **released** · released by **arbiter** · escrow `GCWB3V3KQHY3GWIGACZYYTZRDI25P73HIMP4MXE4GHCYXHXLSPB5XYEM`

| step | tx hash |
|---|---|
| create | `e1ae6eebcb3c60e9b5e45e4ece103ac090bcf6c0efdd3fa4861f963151f471a4` |
| setup | `b050898b45d207f19aca531ab9e3166c853037803ed0174451783b75bff0cd06` |
| lock | `5c71867eb747e8eb7692d248477e93e7d5ab8fd52117ec81ae1960dbe94f226b` |
| release | `3b37fd5af409b539a741b30563520f41f7575b99b3a0a71a489688f1e67c725a` |
| record | `66c3c7487d951dff62e0b4e06f1ae5439862dc11b63e9d8b5a44f3438b9631db` |

## B · missed deadline — pre-signed, time-locked refund submitted after the deadline

- contract id: `f1c6fe0b` · amount 80 XLM · deadline 2026-12-23T16:16:59Z · status **refunded** · escrow `GDUKPIWTNRSXIAOCT56QGEEXAHUHXZVF7T24TVQ5VFRQZNKA24GX76V5`

| step | tx hash |
|---|---|
| create | `b0dd783ae543cc582a3ecc1667d22a29d3be141dbb528ef9873b43d32a763312` |
| setup | `74a7475daa419c1e5b8ff24677390f9be6f93b51c4f4362a7a58e850434203ac` |
| lock | `29d58d56af6376b23680786b1d5e46cece207e31af9ed49ca171fe5b0ee194dc` |
| refund | `58a3b2fb8e9098f6b0e1da83116c5189d95674864baa70b55154fc43921e7761` |

## Verified work record (freelancer)

`python -m dojang verify GDAI55A2WSERZLIPRGJMBF6XA2MNP6GAJQGZB4PPLYFQ2BG66NZ6M6GM` → **2 of 2 verified on chain**

| ref | account data value | release tx | paid | verified |
|---|---|---|---|---|
| `779db8ab` | `v1;50 XLM;c=GA5O..ADRN;2026-12-23` | `3b37fd5af409b539…` | 50.0000000 XLM | True |
| `9b4f65b6` | `v1;120 XLM;c=GA5O..ADRN;2026-12-23` | `e0e69ba74c17a15c…` | 120.0000000 XLM | True |

## Chain-only audit (`contract audit`) — rebuilt from Horizon, ignores the local store


**contract 9b4f65b6 → state `released`** (escrow `GBRNLIT5OF5QJMIXJL3VQYHCTZRAKUH6YMCEGHKPP4DHKLCJLQRBAONM`)

| # | kind | ledger | memo | tx |
|---|---|---|---|---|
| 1 | fund | 6403779 | `dojang:fund:9b4f65b6` | `aa8d1d233fde2c880c55fc7e1425e69d107628f684f714e5d63efcf83bce740a` |
| 2 | setup | 6403780 | `` | `39d530368fc2e839baa493225a6c024086a2325d8cd44d926bc2c307d7d94e48` |
| 3 | setup | 6403781 | `` | `f16a5d684e103a5064daa63a73888b39a405495ca7928fa66e195a1ac4fbdef9` |
| 4 | release | 6403782 | `dojang:release:9b4f65b6` | `e0e69ba74c17a15c87fcf2026fb87eec8fe50d39fe752379f1d96cc52c436d9f` |

**contract f1c6fe0b → state `refunded`** (escrow `GDUKPIWTNRSXIAOCT56QGEEXAHUHXZVF7T24TVQ5VFRQZNKA24GX76V5`)

| # | kind | ledger | memo | tx |
|---|---|---|---|---|
| 1 | fund | 6403789 | `dojang:fund:f1c6fe0b` | `b0dd783ae543cc582a3ecc1667d22a29d3be141dbb528ef9873b43d32a763312` |
| 2 | setup | 6403790 | `` | `74a7475daa419c1e5b8ff24677390f9be6f93b51c4f4362a7a58e850434203ac` |
| 3 | setup | 6403791 | `` | `29d58d56af6376b23680786b1d5e46cece207e31af9ed49ca171fe5b0ee194dc` |
| 4 | refund | 6403794 | `dojang:refund:f1c6fe0b` | `58a3b2fb8e9098f6b0e1da83116c5189d95674864baa70b55154fc43921e7761` |
