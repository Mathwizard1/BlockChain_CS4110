import json

def hamming_distance(a: int, b: int) -> int:
    """Number of bit positions at which the two integers differ."""
    return (a ^ b).bit_count()

def parse_json(data: object) -> bytes:
    """
    Serialize JSON data deterministically.

    Rules:
    - UTF-8 encoding
    - UTF-8 output without ASCII escaping
    - sorted object keys
    - no insignificant whitespace
    """
    serialized = json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return serialized.encode("utf-8")