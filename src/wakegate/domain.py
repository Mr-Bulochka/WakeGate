import re
from dataclasses import dataclass

_MAC_RE = re.compile(r"[0-9a-f]{2}([:-]?)(?:[0-9a-f]{2}\1){4}[0-9a-f]{2}", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Host:
    name: str
    ip: str
    mac: str
    port: int


def normalize_mac(value: str) -> str:
    """Return 12 lowercase hex digits; reject malformed and group addresses."""
    if not _MAC_RE.fullmatch(value):
        raise ValueError("invalid MAC address")
    mac = re.sub(r"[:-]", "", value).lower()
    if int(mac[:2], 16) & 1 or not int(mac, 16):
        raise ValueError("MAC address must be unicast and non-zero")
    return mac
