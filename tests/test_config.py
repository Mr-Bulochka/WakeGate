import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from wakegate.config import ConfigError, Settings, load_settings, load_token
from wakegate.config.models import RouterConfig
from wakegate.domain import Host

TOKEN = "123456:" + "a" * 35


def test_example_is_valid(raw):
    settings = Settings.model_validate(raw)
    assert settings.router.ip == "192.168.88.1"
    assert settings.registry()["aabbccddee01"] == Host("PC-01", "192.168.88.11", "aabbccddee01", 9)


def test_port_precedence(raw):
    raw["router"]["port"] = 7
    raw["hosts"][1]["port"] = 40002
    assert [host.port for host in Settings.model_validate(raw).registry().values()] == [7, 40002]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(admins=[]),
        lambda r: r.update(admins=["1"]),
        lambda r: r.update(admins=[True]),
        lambda r: r.update(admins=[-100]),
        lambda r: r.update(admins=[0]),
        lambda r: r.update(unknown=1),
        lambda r: r.pop("router"),
        lambda r: r["router"].update(address="192.168.88.300/24"),
        lambda r: r["router"].update(address="192.168.88.255/24"),
        lambda r: r["router"].update(address="192.168.88.0/24"),
        lambda r: r["router"].update(port=0),
        lambda r: r["router"].update(port=65536),
        lambda r: r.update(hosts=[]),
        lambda r: r["hosts"][0].update(ip="10.0.0.1"),
        lambda r: r["hosts"][0].update(ip="192.168.88.1"),
        lambda r: r["hosts"][0].update(ip="192.168.88.255"),
        lambda r: r["hosts"][0].update(mac="AA:BB"),
        lambda r: r["hosts"][0].update(mac="AA:BB-CC:DD:EE:01"),
        lambda r: r["hosts"][0].update(mac="FF:FF:FF:FF:FF:FF"),
        lambda r: r["hosts"][0].update(mac="00:00:00:00:00:00"),
        lambda r: r["hosts"][0].update(name="a\nb"),
        lambda r: r["hosts"][0].update(name=""),
        lambda r: r["hosts"][1].update(mac="aa-bb-cc-dd-ee-01"),
        lambda r: r["hosts"][1].update(ip="192.168.88.11"),
        lambda r: r["hosts"][1].update(name="PC-01"),
        lambda r: r.update(limits={"window": 0}),
    ],
)
def test_invalid_rejected(raw, mutate):
    mutate(raw)
    with pytest.raises(ValidationError):
        Settings.model_validate(raw)


@pytest.mark.parametrize(
    ("address", "error"),
    [
        ("192.168.88.1", "prefix is required"),
        ("192.168.88.255/24", "unicast"),
        ("192.168.88.0/24", "unicast"),
        ("224.0.0.1/24", "unicast"),
        ("0.0.0.0/0", "unicast"),
        ("127.0.0.1/8", "unicast"),
        ("169.254.1.1/16", "unicast"),
        ("255.255.255.255/31", "unicast"),
        ("8.8.8.8/24", "public"),
    ],
)
def test_router_address_rejected(address, error):
    with pytest.raises(ValidationError, match=error):
        RouterConfig(address=address)


@pytest.mark.parametrize("address", ["10.0.0.1/8", "172.16.0.1/12", "100.64.0.1/10", "10.0.0.0/31"])
def test_router_address_accepted(address):
    assert RouterConfig(address=address).ip == address.split("/")[0]


@pytest.mark.parametrize("name", [" PC", "PC ", "x" * 33])
def test_host_name_rejected(raw, name):
    raw["hosts"][0]["name"] = name
    with pytest.raises(ValidationError, match="name"):
        Settings.model_validate(raw)


def test_limits_upper_bound(raw):
    raw["limits"] = {"window": 3601}
    with pytest.raises(ValidationError, match="window"):
        Settings.model_validate(raw)


def test_lower_bounds_accepted(raw):
    raw["admins"] = [1]
    raw["router"]["port"] = 1
    settings = Settings.model_validate(raw)
    assert settings.admins == {1}
    assert settings.router.port == 1


def test_misplaced_secret_not_echoed(tmp_path):
    text = (Path(__file__).parent.parent / "config.example.toml").read_text("utf-8")
    (tmp_path / "config.toml").write_text(f'token = "{TOKEN}"\n{text}', "utf-8")
    with pytest.raises(ConfigError, match="token") as error:
        load_settings(tmp_path / "config.toml")
    assert TOKEN not in str(error.value)


def test_config_with_bom(tmp_path):
    text = (Path(__file__).parent.parent / "config.example.toml").read_text("utf-8")
    (tmp_path / "config.toml").write_text(text, "utf-8-sig")
    assert load_settings(tmp_path / "config.toml").router.ip == "192.168.88.1"


def test_non_utf8_files(tmp_path, monkeypatch):
    monkeypatch.delenv("WAKEGATE_TOKEN", raising=False)
    for name, load in (("config.toml", load_settings), (".env", load_token)):
        path = tmp_path / name
        path.write_bytes(b"\xff\xfe\x00")
        path.chmod(0o600)
        with pytest.raises(ConfigError):
            load(path)


def test_load_settings_errors(tmp_path):
    path = tmp_path / "config.toml"
    with pytest.raises(ConfigError):
        load_settings(path)
    path.write_text("admins = [", "utf-8")
    with pytest.raises(ConfigError):
        load_settings(path)
    path.write_text("admins = [1]", "utf-8")
    with pytest.raises(ConfigError, match="router"):
        load_settings(path)


def write_env(path, value, mode=0o600):
    path.write_text(f"WAKEGATE_TOKEN={value}\n", "utf-8")
    path.chmod(mode)


def test_token_from_file(tmp_path, monkeypatch):
    monkeypatch.delenv("WAKEGATE_TOKEN", raising=False)
    write_env(tmp_path / ".env", TOKEN)
    token = load_token(tmp_path / ".env")
    assert token.get_secret_value() == TOKEN
    assert TOKEN not in repr(token)


def test_environment_overrides_file(tmp_path, monkeypatch):
    monkeypatch.setenv("WAKEGATE_TOKEN", TOKEN)
    write_env(tmp_path / ".env", "999999:" + "b" * 35)
    assert load_token(tmp_path / ".env").get_secret_value() == TOKEN


def test_bad_token_not_echoed(tmp_path, monkeypatch):
    monkeypatch.setenv("WAKEGATE_TOKEN", "not-a-token")
    with pytest.raises(ConfigError) as error:
        load_token(tmp_path / ".env")
    assert str(error.value) == "WAKEGATE_TOKEN is malformed"


def test_missing_token(tmp_path, monkeypatch):
    monkeypatch.delenv("WAKEGATE_TOKEN", raising=False)
    with pytest.raises(ConfigError):
        load_token(tmp_path / ".env")


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_open_permissions_rejected(tmp_path, monkeypatch):
    monkeypatch.delenv("WAKEGATE_TOKEN", raising=False)
    write_env(tmp_path / ".env", TOKEN, 0o644)
    with pytest.raises(ConfigError, match="0600"):
        load_token(tmp_path / ".env")


def test_endpoint_overrides_destination(raw):
    raw["router"]["endpoint"] = "10.77.0.1"
    router = Settings.model_validate(raw).router
    assert (router.ip, router.destination) == ("192.168.88.1", "10.77.0.1")


@pytest.mark.parametrize(
    ("endpoint", "error"),
    [
        ("192.168.88.255", "outside the LAN"),
        ("192.168.88.50", "outside the LAN"),
        ("255.255.255.255", "unicast"),
        ("127.0.0.1", "unicast"),
        ("8.8.8.8", "public"),
    ],
)
def test_endpoint_rejected(raw, endpoint, error):
    raw["router"]["endpoint"] = endpoint
    with pytest.raises(ValidationError, match=error):
        Settings.model_validate(raw)
