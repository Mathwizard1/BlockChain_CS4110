from __future__ import annotations

from enum import Enum

from .transaction import PrevOutput, TxOutput
from .util import InsufficientFunds

# strategy

class CoinSelection(Enum):
    SMALLEST_FIRST = "smallest-first"
    LARGEST_FIRST = "largest-first"


def select_coins(utxos: list[tuple[PrevOutput, TxOutput]], target: int, strategy: CoinSelection = CoinSelection.SMALLEST_FIRST
    ) -> list[tuple[PrevOutput, TxOutput]]:
    """
    Choose coins from `utxos` summing to at least `target`.
    Deterministic for a given (utxos, target, strategy)
    """
    if target <= 0:
        raise ValueError("target must be > 0")

    if strategy is CoinSelection.SMALLEST_FIRST:
        ordered = sorted(utxos, key=lambda c: (c[1].value, c[0].txid, c[0].index))
    else:
        ordered = sorted(utxos, key=lambda c: (-c[1].value, c[0].txid, c[0].index))

    selected: list[tuple[PrevOutput, TxOutput]] = []
    total = 0
    for prev_output, tx_output in ordered:
        if total >= target:
            break
        selected.append((prev_output, tx_output))
        total += tx_output.value

    if total < target:
        raise InsufficientFunds(
            target=target,
            available=sum(o.value for _, o in utxos),
            coin_count=len(utxos),
        )
    return selected