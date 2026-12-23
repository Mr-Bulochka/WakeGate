import os
import re
import tomllib
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr, ValidationError

from wakegate.config.errors import ConfigError
from wakegate.config.models import Settings

TOKEN_VAR = "WAKEGATE_TOKEN"  # noqa: S105
_TOKEN_RE = re.compile(r"[0-9]+:[A-Za-z0-9_-]{30,}")


def load_token(env_file: Path) -> SecretStr:
    """Process environment takes precedence over the .env file."""
    token = os.environ.get(TOKEN_VAR)
    if not token and env_file.is_file():
        _require_private(env_file)
        try:
            token = dotenv_values(env_file, interpolate=False).get(TOKEN_VAR)
        except (OSError, UnicodeDecodeError) as exc:
            raise ConfigError(f"{env_file.name}: unreadable") from exc
    if not token:
        raise ConfigError(f"{TOKEN_VAR} is not set")
    if not _TOKEN_RE.fullmatch(token):
        raise ConfigError(f"{TOKEN_VAR} is malformed")
    return SecretStr(token)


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
        raise ConfigError(f"{path.name}: {_describe(exc)}") from exc


def _describe(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, error['loc'])) or 'config'}: {error['msg']}"
        for error in exc.errors(include_input=False, include_url=False)
    )


def _require_private(path: Path) -> None:
    # Windows mode bits do not reflect ACLs.
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ConfigError(f"{path.name}: permissions too open, expected 0600")
