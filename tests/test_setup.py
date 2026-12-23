import os
import sys
from types import SimpleNamespace

import pytest

from wakegate import __main__ as cli
from wakegate.config import load_settings, load_token
from wakegate.setup import run_setup

TOKEN = "123456:" + "a" * 35


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    monkeypatch.delenv("WAKEGATE_TOKEN", raising=False)
    monkeypatch.delenv("WAKEGATE_TOTP_SECRET", raising=False)


def script(*answers):
    remaining = list(answers)

    def ask(prompt):
        if not remaining:
            raise EOFError
        return remaining.pop(0)

    ask.remaining = remaining
    return ask


def test_result_is_loadable(tmp_path, capsys):
    name = 'ПК "1" \\ 🙂'
    ask = script("5, 6", "192.168.88.1", "", name, "192.168.88.11", "AA:BB:CC:DD:EE:01", "")
    assert run_setup(tmp_path, ask, script(TOKEN))
    settings = load_settings(tmp_path / "config.toml")
    assert settings.admins == {5, 6}
    assert (settings.router.ip, settings.router.port) == ("192.168.88.1", 9)
    assert [host.name for host in settings.hosts] == [name]
    assert load_token(tmp_path / ".env").get_secret_value() == TOKEN
    assert TOKEN not in capsys.readouterr().out
    if os.name == "posix":
        assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600


def test_invalid_answers_are_asked_again(tmp_path):
    ask = script(
        *("me", "0", "5"),
        *("8.8.8.8", "", "192.168.88.1/24", "x", "192.168.88.1/24", "70000", "192.168.88.1/24", "40000"),
        *("", "192.168.88.11", "AA:BB:CC:DD:EE:01"),
        *("PC", "10.0.0.1", "AA:BB:CC:DD:EE:01"),
        *("PC", "192.168.88.11", "AA:BB:CC:DD:EE:01"),
        *("PC", "192.168.88.12", "AA:BB:CC:DD:EE:02"),
        *("PC-2", "192.168.88.12", "AA:BB:CC:DD:EE:02"),
        "",
    )
    assert run_setup(tmp_path, ask, script("wrong", TOKEN))
    assert ask.remaining == []
    settings = load_settings(tmp_path / "config.toml")
    assert settings.router.port == 40000
    assert [host.name for host in settings.hosts] == ["PC", "PC-2"]


def test_existing_files_kept_unless_confirmed(tmp_path):
    (tmp_path / ".env").write_text("keep", "utf-8")
    assert not run_setup(tmp_path, script(""), script())
    assert (tmp_path / ".env").read_text("utf-8") == "keep"
    assert not (tmp_path / "config.toml").exists()


def test_interrupted_setup_writes_nothing(tmp_path):
    with pytest.raises(EOFError):
        run_setup(tmp_path, script("5", "192.168.88.1"), script(TOKEN))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("tty", "asked"), [(True, True), (False, False)])
def test_first_start_offers_setup_only_in_a_terminal(tmp_path, monkeypatch, tty, asked):
    calls = []
    monkeypatch.setattr(cli, "run_setup", lambda home: calls.append(home))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: tty))
    monkeypatch.setattr(sys, "argv", ["wakegate", "--home", str(tmp_path)])
    with pytest.raises(SystemExit, match="--init"):
        cli.main()
    assert bool(calls) is asked


def test_init_interrupted_exits_cleanly(tmp_path, monkeypatch):
    def interrupted(home):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_setup", interrupted)
    monkeypatch.setattr(sys, "argv", ["wakegate", "--home", str(tmp_path), "--init"])
    with pytest.raises(SystemExit, match="nothing written"):
        cli.main()
