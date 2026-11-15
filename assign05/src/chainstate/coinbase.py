from __future__ import annotations

from utxo_ledger import (
    Transaction, TxInput, TxOutput, PrevOutput, UTXOLedger, P2PKH,
)
from utxo_ledger.util import MAX_MONEY

from .util import COINBASE_INDEX, NULL_HASH, ValidationError


class Coinbase:
    """
    Coinbase

    Coinbase txs with single input references the null outpoint (NULL_HASH, COINBASE_INDEX). 
    They are inserted into a ledger via UTXOLedger.seed() instead.
    """

    @staticmethod
    def is_coinbase(tx: Transaction) -> bool:
        return (
            len(tx.inputs) == 1
            and tx.inputs[0].prev_output.txid == NULL_HASH
            and tx.inputs[0].prev_output.index == COINBASE_INDEX
        )

    @classmethod
    def build(cls, height: int, reward: int, miner_pubkey: bytes,
            extra: bytes = b"") -> Transaction:
        """
        Build a coinbase Transaction.
        """
        if not (0 <= height < (1 << 32)):
            raise ValidationError("height out of uint32 range")
        if reward < 0 or reward > MAX_MONEY:
            raise ValidationError("reward out of range")

        inp = TxInput(
            prev_output=PrevOutput(txid=NULL_HASH, index=COINBASE_INDEX),
            public_key=f"h={height};".encode() + extra,
            signature=b"",
        )
        out = TxOutput(
            value=reward,
            script=P2PKH.for_key(miner_pubkey).to_script(),
        )
        return Transaction(inputs=(inp,), outputs=(out,))

    @staticmethod
    def validate(tx: Transaction, reward: int) -> None:
        if not Coinbase.is_coinbase(tx):
            raise ValidationError("not a coinbase")
        if not tx.outputs:
            raise ValidationError("coinbase has no outputs")
        
        total = 0
        for out in tx.outputs:
            if out.value < 0 or out.value > MAX_MONEY:
                raise ValidationError("coinbase output out of range")
            total += out.value
        if total > reward:
            raise ValidationError(f"coinbase exceeds reward ({total} > {reward})")

    @staticmethod
    def seed(ledger: UTXOLedger, tx: Transaction) -> None:
        """
        Insert coinbase outputs into `ledger` via UTXOLedger.seed()
        """
        txid = tx.txid()
        for idx, out in enumerate(tx.outputs):
            ledger.seed(PrevOutput(txid=txid, index=idx), out)