from __future__ import annotations

import random

import pytest

from utxo_ledger import (
    CoinSelection, PrevOutput, TxOutput, UTXOLedger,
)
from utxo_ledger.util import InsufficientFunds
from utxo_ledger.coin_selection import select_coins
from conftest import print_result


def _coins(alice_lock) -> list[tuple[PrevOutput, TxOutput]]:
    """Three coins for selection testing: 10, 40, 100 (total 150)."""
    script = alice_lock.to_script()
    return [
        (PrevOutput("b" * 64, 0), TxOutput(10, script)),
        (PrevOutput("b" * 64, 1), TxOutput(40, script)),
        (PrevOutput("b" * 64, 2), TxOutput(100, script)),
    ]


# smallest-first

@print_result
def test_smallest_first_picks_smallest_coins(alice_lock):
    coins = _coins(alice_lock)
    selected = select_coins(coins, target=45,
                            strategy=CoinSelection.SMALLEST_FIRST)
    values = [o.value for _, o in selected]
    assert values == [10, 40]


@print_result
def test_smallest_first_exact_match(alice_lock):
    coins = _coins(alice_lock)
    selected = select_coins(coins, target=150,
                            strategy=CoinSelection.SMALLEST_FIRST)
    assert [o.value for _, o in selected] == [10, 40, 100]


@print_result
def test_smallest_first_stops_early_once_covered(alice_lock):
    coins = _coins(alice_lock)
    # target=10 should pick just the 10
    selected = select_coins(coins, target=10,
                            strategy=CoinSelection.SMALLEST_FIRST)
    assert [o.value for _, o in selected] == [10]


# largest-first

@print_result
def test_largest_first_picks_largest_coin(alice_lock):
    coins = _coins(alice_lock)
    selected = select_coins(coins, target=45,
                            strategy=CoinSelection.LARGEST_FIRST)
    assert [o.value for _, o in selected] == [100]   # one coin


@print_result
def test_largest_first_multi_coin(alice_lock):
    coins = _coins(alice_lock)
    selected = select_coins(coins, target=120,
                            strategy=CoinSelection.LARGEST_FIRST)
    assert [o.value for _, o in selected] == [100, 40]


# determinism

@print_result
def test_selection_is_deterministic(alice_lock):
    coins = _coins(alice_lock)
    a = select_coins(coins, 45, CoinSelection.SMALLEST_FIRST)
    b = select_coins(coins, 45, CoinSelection.SMALLEST_FIRST)
    assert [po for po, _ in a] == [po for po, _ in b]


@print_result
def test_selection_order_is_stable_across_input_permutation(alice_lock):
    coins = _coins(alice_lock)
    a = select_coins(coins, 45, CoinSelection.SMALLEST_FIRST)
    shuffled = coins.copy()
    random.shuffle(shuffled)
    b = select_coins(shuffled, 45, CoinSelection.SMALLEST_FIRST)
    assert [po for po, _ in a] == [po for po, _ in b]


@print_result
def test_tie_broken_by_txid_then_index(alice_lock):
    script = alice_lock.to_script()
    coins = [
        (PrevOutput("b" * 64, 1), TxOutput(50, script)),
        (PrevOutput("b" * 64, 0), TxOutput(50, script)),
        (PrevOutput("a" * 64, 0), TxOutput(50, script)),
    ]
    selected = select_coins(coins, target=50,
                            strategy=CoinSelection.SMALLEST_FIRST)
    assert len(selected) == 1
    po, _ = selected[0]
    assert po == PrevOutput("a" * 64, 0)


# insufficient funds

@print_result
def test_insufficient_funds_raises(alice_lock):
    coins = _coins(alice_lock)
    with pytest.raises(InsufficientFunds) as ei:
        select_coins(coins, target=500)
    assert ei.value.target == 500
    assert ei.value.available == 150
    assert ei.value.coin_count == 3


@print_result
def test_empty_utxos_raises(alice_lock):
    with pytest.raises(InsufficientFunds) as ei:
        select_coins([], target=1)
    assert ei.value.available == 0
    assert ei.value.coin_count == 0


# argument validation

@print_result
def test_zero_target_raises(alice_lock):
    coins = _coins(alice_lock)
    with pytest.raises(ValueError):
        select_coins(coins, target=0)


@print_result
def test_negative_target_raises(alice_lock):
    coins = _coins(alice_lock)
    with pytest.raises(ValueError):
        select_coins(coins, target=-5)


# integration

@print_result
def test_selects_from_ledger_list_utxos(alice_lock):
    ledger = UTXOLedger()
    ledger.seed(PrevOutput("b" * 64, 0), TxOutput(10, alice_lock.to_script()))
    ledger.seed(PrevOutput("b" * 64, 1), TxOutput(40, alice_lock.to_script()))
    ledger.seed(PrevOutput("b" * 64, 2), TxOutput(100, alice_lock.to_script()))

    selected = select_coins(ledger.list_utxos(), target=45,
                            strategy=CoinSelection.SMALLEST_FIRST)
    assert [o.value for _, o in selected] == [10, 40]
    # Every selected outpoint is a live UTXO in the ledger
    for po, _ in selected:
        assert ledger.lookup(po) is not None