from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from utxo_ledger import (
    CoinSelection, KeyPair, LedgerError, P2PKH, PrevOutput, Transaction,
    TxInput, TxOutput, UTXOLedger, ValidationError,
)
from utxo_ledger.coin_selection import select_coins
from utxo_ledger.util import (
    DATA_FOLDER, LEDGER_FILE, MAX_MONEY, InsufficientFunds,
)

# ledger helper

def coins_of(ledger, kp):
    mine = P2PKH.for_key(kp.public_bytes)
    return [(po, o) for po, o in ledger.list_utxos()
            if P2PKH.from_script(o.script) == mine]


def balance_of(ledger, kp):
    return sum(o.value for _, o in coins_of(ledger, kp))


def build_payment(ledger, sender, recipient_pub, amount, fee,
                  strategy=CoinSelection.SMALLEST_FIRST):
    if amount <= 0:
        raise ValueError("amount must be > 0")
    if fee < 0:
        raise ValueError("fee must be >= 0")

    selected = select_coins(coins_of(ledger, sender), amount + fee, strategy)
    total_in = sum(o.value for _, o in selected)
    change = total_in - amount - fee

    outputs = [TxOutput(amount, P2PKH.for_key(recipient_pub).to_script())]
    if change > 0:
        outputs.append(TxOutput(change, P2PKH.for_key(sender.public_bytes).to_script()))

    unsigned = Transaction(
        inputs=tuple(TxInput(po, sender.public_bytes, b"") for po, _ in selected),
        outputs=tuple(outputs),
    )
    signed = tuple(
        TxInput(i.prev_output, i.public_key, sender.sign(unsigned.sighash_for_input(n)))
        for n, i in enumerate(unsigned.inputs)
    )
    return unsigned.with_inputs(signed)


# trace helper

def try_apply(ledger, tx, label):
    try:
        txid = ledger.apply(tx)
    except (ValidationError, LedgerError) as e:
        print(f"  [REJECT] {label} → {e.code}: {e.detail}")
        return False
    print(f"  [ACCEPT] {label} → txid={txid[:16]}… fee={ledger.fee_for(txid)}")
    return True


def show_balances(ledger, parties):
    print("  balances: " + "   ".join(
        f"{name}={balance_of(ledger, kp)}" for name, kp in parties.items()
    ))


def main() -> None:
    print("UTXO LEDGER")
    print(f"Coin selection: {CoinSelection.SMALLEST_FIRST.value} (deterministic)")

    # KEYS & LOCKS
    print("\n KEYS & P2PKH LOCKS ")
    alice, bob, carol = KeyPair(), KeyPair(), KeyPair()
    parties = {"alice": alice, "bob": bob, "carol": carol}
    for name, kp in parties.items():
        print(f"  {name:6s} p2pkh = {P2PKH.for_key(kp.public_bytes).key_hash.hex()}")

    # SEED
    print("\n SEED: ALICE HAS 40 + 70 ")
    ledger = UTXOLedger()
    funding = "a" * 64
    alice_lock = P2PKH.for_key(alice.public_bytes).to_script()
    ledger.seed(PrevOutput(funding, 0), TxOutput(40, alice_lock))
    ledger.seed(PrevOutput(funding, 1), TxOutput(70, alice_lock))
    print(f"  PrevOutput({funding[:8]}…,0) → 40    PrevOutput({funding[:8]}…,1) → 70")
    print(f"  total_supply = {ledger.total_supply()}")
    show_balances(ledger, parties)

    # CANONICAL TXID
    print("\n TXID IS CANONICAL ")
    probe = Transaction(
        inputs=(TxInput(PrevOutput(funding, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(40, alice_lock),),
    )
    print(f"  txid = {probe.txid()}")
    print(f"  same shape twice = {probe.txid() == probe.txid()}")

    # ASSIGNMENT EXAMPLE
    print("\n ALICE PAYS BOB 85, FEE 2 → CHANGE 23 ")
    payment = build_payment(ledger, alice, bob.public_bytes, amount=85, fee=2)
    print(f"  inputs  = {[(i.prev_output.txid[:8], i.prev_output.index) for i in payment.inputs]}")
    print(f"  outputs = {[o.value for o in payment.outputs]}   (expected [85, 23])")
    try_apply(ledger, payment, "payment alice→bob 85 (fee 2)")
    show_balances(ledger, parties)
    assert balance_of(ledger, alice) == 23
    assert balance_of(ledger, bob) == 85
    assert ledger.fee_for(payment.txid()) == 2
    print(f"  fee recorded = {ledger.fee_for(payment.txid())}")

    # COIN SELECTION DETERMINISM
    print("\n COIN SELECTION IS DETERMINISTIC ")
    a = build_payment(ledger, bob, carol.public_bytes, amount=50, fee=1)
    b = build_payment(ledger, bob, carol.public_bytes, amount=50, fee=1)
    print(f"  strategy = {CoinSelection.SMALLEST_FIRST.value}")
    print(f"  two builds identical txid = {a.txid() == b.txid()}")

    # EXTRA ACCEPTED PAYMENTS
    print("\n ALICE PAYS CAROL 10, FEE 1 ")
    alice_to_carol = build_payment(ledger, alice, carol.public_bytes, amount=10, fee=1)
    print(f"  inputs  = {[(i.prev_output.txid[:8], i.prev_output.index) for i in alice_to_carol.inputs]}")
    print(f"  outputs = {[o.value for o in alice_to_carol.outputs]}   (expected [10, 12])")
    try_apply(ledger, alice_to_carol, "payment alice→carol 10 (fee 1)")
    show_balances(ledger, parties)
    assert balance_of(ledger, alice) == 12     # 23 - 10 - 1
    assert balance_of(ledger, carol) == 10

    print("\n BOB PAYS CAROL 20, FEE 1 ")
    bob_to_carol = build_payment(ledger, bob, carol.public_bytes, amount=20, fee=1)
    print(f"  inputs  = {[(i.prev_output.txid[:8], i.prev_output.index) for i in bob_to_carol.inputs]}")
    print(f"  outputs = {[o.value for o in bob_to_carol.outputs]}   (expected [20, 64])")
    try_apply(ledger, bob_to_carol, "payment bob→carol 20 (fee 1)")
    show_balances(ledger, parties)
    assert balance_of(ledger, bob) == 64       # 85 - 20 - 1
    assert balance_of(ledger, carol) == 30     # 10 + 20
    assert balance_of(ledger, alice) == 12

    # REJECTIONS
    print("\n REJECT: REPLAY SAME TX ")
    try_apply(ledger, payment, "replay")
    print(f"  bob still = {balance_of(ledger, bob)} (expected 64)")

    print("\n REJECT: SECOND SPEND OF CONSUMED OUTPOINT (new tx) ")
    consumed = PrevOutput(funding, 0)
    t0 = Transaction(
        inputs=(TxInput(consumed, alice.public_bytes, b""),),
        outputs=(TxOutput(40, P2PKH.for_key(bob.public_bytes).to_script()),),
    )
    dummy = t0.with_inputs((
        TxInput(consumed, alice.public_bytes, alice.sign(t0.sighash_for_input(0))),
    ))
    try_apply(ledger, dummy, "spend consumed outpoint")

    print("\n REJECT: NONEXISTENT INPUT ")
    ghost = Transaction(
        inputs=(TxInput(PrevOutput("f" * 64, 0), alice.public_bytes, b"\x00" * 64),),
        outputs=(TxOutput(10, P2PKH.for_key(bob.public_bytes).to_script()),),
    )
    try_apply(ledger, ghost, "unknown input")

    print("\n REJECT: REPEATED OUTPOINT IN ONE TX ")
    alice_change_po = PrevOutput(alice_to_carol.txid(), 1)   # alice's 12-unit change
    dup = Transaction(
        inputs=(TxInput(alice_change_po, alice.public_bytes, b"\x00" * 64),
                TxInput(alice_change_po, alice.public_bytes, b"\x00" * 64)),
        outputs=(TxOutput(12, P2PKH.for_key(bob.public_bytes).to_script()),),
    )
    try_apply(ledger, dup, "duplicate input")

    print("\n REJECT: BAD SIGNATURE (tampered after signing) ")
    good0 = Transaction(
        inputs=(TxInput(alice_change_po, alice.public_bytes, b""),),
        outputs=(TxOutput(10, P2PKH.for_key(carol.public_bytes).to_script()),
                 TxOutput(2,  P2PKH.for_key(alice.public_bytes).to_script())),
    )
    sig = alice.sign(good0.sighash_for_input(0))
    tampered = Transaction(
        inputs=(TxInput(alice_change_po, alice.public_bytes, sig),),
        outputs=(TxOutput(11, P2PKH.for_key(carol.public_bytes).to_script()),
                 TxOutput(1,  P2PKH.for_key(alice.public_bytes).to_script())),
    )
    try_apply(ledger, tampered, "bad signature")

    print("\n REJECT: NEGATIVE OUTPUT (construction guard) ")
    try:
        TxOutput(-5, alice_lock)
    except ValueError as e:
        print(f"  [REJECT] TxOutput(-5) → {e}")

    print("\n REJECT: EXCESSIVE CREATION ")
    inf0 = Transaction(
        inputs=(TxInput(alice_change_po, alice.public_bytes, b""),),
        outputs=(TxOutput(10_000, P2PKH.for_key(bob.public_bytes).to_script()),),
    )
    inf = inf0.with_inputs((
        TxInput(alice_change_po, alice.public_bytes, alice.sign(inf0.sighash_for_input(0))),
    ))
    try_apply(ledger, inf, "outputs > inputs")

    print("\n REJECT: OVERFLOW (output > MAX_MONEY) ")
    big = MAX_MONEY + 1
    big0 = Transaction(
        inputs=(TxInput(alice_change_po, alice.public_bytes, b""),),
        outputs=(TxOutput(big, P2PKH.for_key(bob.public_bytes).to_script()),),
    )
    big_tx = big0.with_inputs((
        TxInput(alice_change_po, alice.public_bytes, alice.sign(big0.sighash_for_input(0))),
    ))
    try_apply(ledger, big_tx, f"output={big} > MAX_MONEY")

    print("\n REJECT: INSUFFICIENT FUNDS ")
    try:
        build_payment(ledger, alice, bob.public_bytes, amount=1000, fee=0)
    except InsufficientFunds as e:
        print(f"  [REJECT] alice only has 12 → {e}")

    print("\n REJECT: INCORRECT CHANGE ")
    bad0 = Transaction(
        inputs=(TxInput(alice_change_po, alice.public_bytes, b""),),
        outputs=(TxOutput(10, P2PKH.for_key(carol.public_bytes).to_script()),
                 TxOutput(1,  P2PKH.for_key(alice.public_bytes).to_script())),
    )
    bad = bad0.with_inputs((
        TxInput(alice_change_po, alice.public_bytes, alice.sign(bad0.sighash_for_input(0))),
    ))
    try_apply(ledger, bad, "incorrect change (10 + 1 ≠ 12)")

    # ATOMICITY
    print("\n ATOMICITY: rejected txs leave state unchanged ")
    before = ledger.snapshot()
    try_apply(ledger, ghost, "atomicity probe")
    print(f"  snapshot unchanged = {before == ledger.snapshot()}")

    # CONSERVATION AUDIT
    print("\n CONSERVATION AUDIT ")
    total_balances = sum(balance_of(ledger, kp) for kp in parties.values())
    total_fees = sum(ledger._fees.values())
    print(f"  sum(balances) = {total_balances}")
    print(f"  sum(fees)     = {total_fees}")
    print(f"  total         = {total_balances + total_fees}   (original supply = 110)")
    print(f"  live supply   = {ledger.total_supply()}          (110 − fees = {110 - total_fees})")
    assert total_balances + total_fees == 110
    assert ledger.total_supply() == 110 - total_fees

    # PERSISTENCE
    print("\n PERSIST & RELOAD ")
    ledger.save(LEDGER_FILE)
    print(f"  saved → {LEDGER_FILE}")
    reloaded = UTXOLedger.load(LEDGER_FILE)
    print(f"  fingerprint equal = {reloaded.snapshot() == ledger.snapshot()}")
    show_balances(reloaded, parties)
    try_apply(reloaded, payment, "replay after reload")
    try_apply(reloaded, dummy, "second spend after reload")

    # FINAL SNAPSHOT
    print("\n FINAL LEDGER SNAPSHOT ")
    DATA_FOLDER.mkdir(exist_ok=True)
    snap = reloaded.snapshot()
    print(json.dumps(snap, indent=2))
    print(f"  total_supply = {snap['total_supply']}   utxos = {len(snap['utxos'])}"
          f"   accepted = {len(snap['accepted'])}")


if __name__ == "__main__":
    main()