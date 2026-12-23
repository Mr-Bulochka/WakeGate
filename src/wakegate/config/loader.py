import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr, ValidationError

from wakegate.config.errors import ConfigError
from wakegate.config.models import Settings
from wakegate.security.totp import decode_secret

TOKEN_VAR = "WAKEGATE_TOKEN"  # noqa: S105
TOTP_VAR = "WAKEGATE_TOTP_SECRET"
_TOKEN_RE = re.compile(r"[0-9]+:[A-Za-z0-9_-]{30,}")


@dataclass(frozen=True, slots=True)
class TotpKey:
    key: bytes = field(repr=False)
    secrets: tuple[str, ...] = field(repr=False)


def load_token(env_file: Path) -> SecretStr:
    token = _read_secret(TOKEN_VAR, env_file)
    if not token:
        raise ConfigError(f"{TOKEN_VAR} is not set")
    return SecretStr(parse_token(token))


def parse_token(token: str) -> str:
    if not _TOKEN_RE.fullmatch(token):
        raise ConfigError(f"{TOKEN_VAR} is malformed")
    return token


def load_totp_key(env_file: Path, *, enabled: bool) -> TotpKey | None:
    secret = _read_secret(TOTP_VAR, env_file)
    # Either half alone is a mistake that would silently leave the panel without the second factor.
    if enabled and not secret:
        raise ConfigError(f"totp is enabled, but {TOTP_VAR} is not set")
    if secret and not enabled:
        raise ConfigError(f"{TOTP_VAR} is set, but totp is not enabled in config.toml")
    if not secret:
        return None
    try:
        return TotpKey(decode_secret(secret), (secret,))
    except ValueError as exc:
        raise ConfigError(f"{TOTP_VAR}: {exc}") from None


def load_settings(path: Path) -> Settings:
    try:
        # utf-8-sig: Windows PowerShell 5.1 writes a BOM.
        raw = tomllib.loads(path.read_text("utf-8-sig"))
    except OSError as exc:
        raise ConfigError(f"{path}: {exc.strerror}") from exc
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path.name}: {exc}") from exc
    try:
        return Settings.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"{path.name}: {describe_errors(exc)}") from exc


def _read_secret(name: str, env_file: Path) -> str | None:
    """Process environment takes precedence over the .env file."""
    if value := os.environ.get(name):
        return value
    if not env_file.is_file():
        return None
    _require_private(env_file)
    try:
        return dotenv_values(env_file, interpolate=False).get(name)
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{env_file.name}: unreadable") from exc


def describe_errors(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, error['loc'])) or 'config'}: {error['msg']}"
        for error in exc.errors(include_input=False, include_url=False)
    )


def _require_private(path: Path) -> None:
    # Windows mode bits do not reflect ACLs.
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ConfigError(f"{path.name}: permissions too open, expected 0600")
