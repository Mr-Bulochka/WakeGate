import json
import os
from collections.abc import Callable
from getpass import getpass
from pathlib import Path
from typing import Any, TypeVar

from pydantic import ValidationError

from wakegate.config.errors import ConfigError
from wakegate.config.loader import TOKEN_VAR, describe_errors, parse_token
from wakegate.config.models import RouterConfig, Settings

T = TypeVar("T")
Ask = Callable[[str], str]


def run_setup(home: Path, ask: Ask = input, ask_secret: Ask = getpass) -> bool:
    """Create .env and config.toml interactively. Nothing is written until every answer is valid."""
    env_file, config_file = home / ".env", home / "config.toml"
    existing = [path.name for path in (env_file, config_file) if path.exists()]
    if existing and ask(f"Overwrite {', '.join(existing)}? [y/N]: ").strip().lower() != "y":
        return False

    token = _until_valid(lambda: parse_token(ask_secret("Bot token (input is hidden): ").strip()))
    admins = _until_valid(lambda: _parse_admins(ask("Telegram user ID (several: comma-separated): ")))
    router = _until_valid(lambda: _parse_router(ask("Router IP: "), ask("Router UDP port [9]: ")))
    hosts: list[dict[str, Any]] = []
    while True:
        name = ask(f"Computer {len(hosts) + 1} name{' (empty: finish)' if hosts else ''}: ").strip()
        if not name and hosts:
            break
        host = {"name": name, "ip": ask("  IP: ").strip(), "mac": ask("  MAC: ").strip()}
        try:
            _validate({"admins": admins, "router": router, "hosts": [*hosts, host]})
        except ConfigError as exc:
            print(f"  {exc}")
            continue
        hosts.append(host)

    config_file.write_text(_render(admins, router, hosts), "utf-8", newline="\n")
    _write_private(env_file, f"{TOKEN_VAR}={token}\n")
    print(f"written: {config_file}, {env_file}")
    return True


def _until_valid(read: Callable[[], T]) -> T:
    while True:
        try:
            return read()
        except ConfigError as exc:
            print(f"  {exc}")


def _parse_admins(text: str) -> list[int]:
    try:
        admins = [int(part) for part in text.split(",")]
    except ValueError:
        raise ConfigError("expected numbers") from None
    if any(admin <= 0 for admin in admins):
        raise ConfigError("expected positive numbers")
    return admins


def _parse_router(address: str, port: str) -> dict[str, Any]:
    address = address.strip()
    if "/" not in address:
        address += "/24"
    if port.strip() and not port.strip().isdecimal():
        raise ConfigError("port: expected a number")
    router = {"address": address, "port": int(port.strip() or 9)}
    try:
        RouterConfig.model_validate(router)
    except ValidationError as exc:
        raise ConfigError(describe_errors(exc)) from None
    return router


def _validate(raw: dict[str, Any]) -> None:
    try:
        Settings.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(describe_errors(exc)) from None


def _render(admins: list[int], router: dict[str, Any], hosts: list[dict[str, Any]]) -> str:
    # JSON strings are valid TOML basic strings as long as non-ASCII is left unescaped.
    def quote(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    lines = [
        f"admins = {admins}",
        "",
        "[router]",
        f"address = {quote(router['address'])}",
        f"port = {router['port']}",
    ]
    for host in hosts:
        lines += ["", "[[hosts]]", *(f"{key} = {quote(host[key])}" for key in ("name", "ip", "mac"))]
    return "\n".join(lines) + "\n"


def _write_private(path: Path, text: str) -> None:
    if path.exists():
        path.chmod(0o600)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
        file.write(text)
