from __future__ import annotations

from utxo_ledger.util import double_sha256, MAX_MONEY

# Global constants

# 256-bit field maximum (compact-target range).
MAX_TARGET: int = (1 << 256) - 1

# Block-header version we emit.
BLOCK_VERSION: int = 1
DEFAULT_BITS: int = 0x207FFFFF

NULL_HASH: str = "00" * 32  # Genesis-linkage sentinel
GENESIS_PUBKEY: bytes = b"\x02" + b"\x00" * 32  # A fixed genesis pubkey

# Coinbase outpoint index
COINBASE_INDEX: int = 0xFFFFFFFF

# Block reward in units.
DEFAULT_REWARD: int = 50_000
if (DEFAULT_REWARD > MAX_MONEY): 
    print(f"WARN: default reward: {DEFAULT_REWARD} out of scale for max: {MAX_MONEY}")

DEFAULT_MINING_CAP: int = 50_000_000
HEADER_SIZE: int = 80


# Errors

class BlockchainError(Exception):
    """Base class for all Assignment-5 errors."""


class ValidationError(BlockchainError):
    """A block (or a header) failed chain-level validation."""


class MiningError(BlockchainError):
    """Mining exceeded its iteration cap without finding a valid nonce."""


class ConfigError(BlockchainError):
    """Bad configuration. Ex: a target that is zero or > MAX_TARGET."""


# Hashing helpers

def sha256d(data: bytes) -> bytes:
    """Bitcoin-style double SHA-256."""
    return double_sha256(data)


def sha256d_int(data: bytes) -> int:
    """Double SHA-256 interpreted as an unsigned big-endian integer."""
    return int.from_bytes(double_sha256(data), "big")


def merkle_root(txids: list[bytes] | list[str]) -> bytes:
    """Bitcoin-style Merkle root over 32-byte txids."""
    level: list[bytes] = []
    for t in txids:
        raw = bytes.fromhex(t) if isinstance(t, str) else bytes(t)
        if len(raw) != 32:
            raise ValidationError("txid must be 32 bytes")
        level.append(raw)
    if not level:
        return b"\x00" * 32
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [double_sha256(level[i] + level[i + 1])
                 for i in range(0, len(level), 2)]
    return level[0]


# Compact target & work

class TargetUtil:
    """Bitcoin-style compact target encoding and work accounting."""

    @staticmethod
    def target_from_compact(bits: int) -> int:
        """Decode Bitcoin's compact target encoding to an integer.

        bits = exponent << 24 | mantissa  (mantissa is 23 bits, sign bit 0).
        """
        exponent = (bits >> 24) & 0xFF
        mantissa = bits & 0x7FFFFF
        if exponent <= 3:
            return mantissa >> (8 * (3 - exponent))
        return mantissa << (8 * (exponent - 3))

    @staticmethod
    def compact_from_target(target: int) -> int:
        """Encode an integer target into Bitcoin's compact form."""
        if target <= 0:
            raise ConfigError("target must be positive")
        if target > MAX_TARGET:
            raise ConfigError("target exceeds MAX_TARGET")
        size = (target.bit_length() + 7) // 8
        if size <= 3:
            compact = target << (8 * (3 - size))
        else:
            compact = target >> (8 * (size - 3))
        if compact & 0x00800000:
            compact >>= 8
            size += 1
        return (size << 24) | (compact & 0x007FFFFF)

    @staticmethod
    def work_of_target(bits: int) -> int:
        """Cumulative-work contribution of a block at this 'bits'."""
        target = TargetUtil.target_from_compact(bits)
        if target <= 0:
            raise ConfigError("zero target")
        if target > MAX_TARGET:
            raise ConfigError("target exceeds MAX_TARGET")
        return MAX_TARGET // (target + 1) + 1

    @staticmethod
    def check_target(bits: int) -> None:
        """Validate a compact target before use."""
        target = TargetUtil.target_from_compact(bits)
        if target <= 0:
            raise ConfigError(f"degenerate target (bits=0x{bits:08x})")
        if target > MAX_TARGET:
            raise ConfigError(f"target exceeds MAX_TARGET (bits=0x{bits:08x})")