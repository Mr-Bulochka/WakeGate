import base64
import binascii
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from enum import StrEnum

from wakegate.security.limits import Clock, SlidingWindow

STEP = 30
DIGITS = 6
DRIFT = 1  # accepted clock skew, in steps
KEY_BYTES = 20
MIN_KEY_BYTES = 16


def generate_secret() -> str:
    return base64.b32encode(secrets.token_bytes(KEY_BYTES)).decode()


def provisioning_uri(secret: str) -> str:
    return f"otpauth://totp/WakeGate?secret={secret}&issuer=WakeGate"


def decode_secret(secret: str) -> bytes:
    text = secret.replace(" ", "").rstrip("=").upper()
    try:
        key = base64.b32decode(text + "=" * (-len(text) % 8))
    except (binascii.Error, ValueError):
        raise ValueError("not a Base32 string") from None
    if len(key) < MIN_KEY_BYTES:
        raise ValueError(f"shorter than {MIN_KEY_BYTES * 8} bits")
    return key


def totp(key: bytes, step: int) -> str:
    """RFC 6238, HMAC-SHA-1."""
    digest = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


class TotpVerifier:
    def __init__(self, key: bytes, clock: Clock = time.time) -> None:
        self._key = key
        self._clock = clock
        self._last_step = -1

    def verify(self, code: str) -> bool:
        current = int(self._clock()) // STEP
        for step in range(current - DRIFT, current + DRIFT + 1):
            # A code is single-use: steps up to the last accepted one are spent.
            if step > self._last_step and hmac.compare_digest(totp(self._key, step), code):
                self._last_step = step
                return True
        return False


class UnlockStatus(StrEnum):
    OK = "ok"
    WRONG_CODE = "wrong_code"
    RATE_LIMITED = "rate_limited"


@dataclass(frozen=True, slots=True)
class UnlockResult:
    status: UnlockStatus
    retry_after: float = 0.0


class Lock:
    """Per-user sessions opened by a TOTP code. State is in memory: a restart locks everyone."""

    def __init__(
        self,
        verifier: TotpVerifier,
        session: float,
        attempts: SlidingWindow,
        clock: Clock = time.monotonic,
    ) -> None:
        self._verifier = verifier
        self._session = session
        self._attempts = attempts
        self._clock = clock
        self._opened: dict[int, float] = {}

    def is_open(self, user_id: int) -> bool:
        opened = self._opened.get(user_id)
        return opened is not None and self._clock() - opened < self._session

    def unlock(self, user_id: int, code: str) -> UnlockResult:
        if wait := self._attempts.acquire(user_id):
            return UnlockResult(UnlockStatus.RATE_LIMITED, wait)
        if not self._verifier.verify(code):
            return UnlockResult(UnlockStatus.WRONG_CODE)
        self._opened[user_id] = self._clock()
        return UnlockResult(UnlockStatus.OK)
