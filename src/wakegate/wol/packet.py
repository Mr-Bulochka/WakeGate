def magic_packet(mac: str) -> bytes:
    """Build a 102-byte magic packet from a normalized MAC."""
    return b"\xff" * 6 + bytes.fromhex(mac) * 16
