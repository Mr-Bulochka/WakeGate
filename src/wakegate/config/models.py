from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    model_validator,
)

from wakegate.domain import Host, normalize_mac


def _printable(value: str) -> str:
    if not value.isprintable() or value != value.strip():
        raise ValueError("must be printable, without surrounding whitespace")
    return value


def _with_prefix(value: object) -> object:
    if not isinstance(value, str) or "/" not in value:
        raise ValueError("subnet prefix is required, e.g. 192.168.88.1/24")
    return value


def _is_assignable(ip: IPv4Address, network: IPv4Network) -> bool:
    if ip not in network:
        return False
    return network.prefixlen >= 31 or ip not in (network.network_address, network.broadcast_address)


Port = Annotated[StrictInt, Field(ge=1, le=65535)]
UserId = Annotated[StrictInt, Field(gt=0)]
Mac = Annotated[StrictStr, AfterValidator(normalize_mac)]
HostName = Annotated[StrictStr, Field(min_length=1, max_length=32), AfterValidator(_printable)]
Seconds = Annotated[StrictInt, Field(ge=1, le=3600)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class RouterConfig(_Model):
    address: Annotated[IPv4Interface, BeforeValidator(_with_prefix)]
    endpoint: IPv4Address | None = None
    port: Port = 9

    @property
    def ip(self) -> str:
        return str(self.address.ip)

    @property
    def destination(self) -> str:
        """Where packets go: the LAN address, or a tunnel address when `endpoint` is set."""
        return str(self.endpoint or self.address.ip)

    @model_validator(mode="after")
    def _check_unicast(self) -> Self:
        # A broadcast destination would reach the computers directly, bypassing the router.
        network = self.address.network
        if not _is_assignable(self.address.ip, network):
            raise ValueError("router address must be a unicast host address")
        if self.endpoint and self.endpoint in network:
            raise ValueError("router endpoint must be outside the LAN subnet")
        for ip in filter(None, (self.address.ip, self.endpoint)):
            if ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise ValueError(f"router: {ip} is not a unicast host address")
            if ip.is_global:
                raise ValueError(f"router: {ip} must not be public")
        return self


class TotpConfig(_Model):
    enabled: StrictBool = False
    session_hours: Annotated[StrictInt, Field(ge=1, le=168)] = 12


class LimitsConfig(_Model):
    host_cooldown: Seconds = 5
    requests: Annotated[StrictInt, Field(ge=1, le=1000)] = 10
    window: Seconds = 60


class HostConfig(_Model):
    name: HostName
    ip: IPv4Address
    mac: Mac
    port: Port | None = None


class Settings(_Model):
    admins: Annotated[frozenset[UserId], Field(min_length=1)]
    router: RouterConfig
    hosts: Annotated[tuple[HostConfig, ...], Field(min_length=1)]
    limits: LimitsConfig = LimitsConfig()
    totp: TotpConfig = TotpConfig()

    @model_validator(mode="after")
    def _check_hosts(self) -> Self:
        network = self.router.address.network
        for host in self.hosts:
            if not _is_assignable(host.ip, network):
                raise ValueError(f"{host.name}: {host.ip} is not a host address in {network}")
            if host.ip == self.router.address.ip:
                raise ValueError(f"{host.name}: IP belongs to the router")
        for field in ("name", "ip", "mac"):
            values = [getattr(host, field) for host in self.hosts]
            if len(set(values)) != len(values):
                raise ValueError(f"hosts: duplicate {field}")
        return self

    def registry(self) -> dict[str, Host]:
        return {
            host.mac: Host(host.name, str(host.ip), host.mac, host.port or self.router.port)
            for host in self.hosts
        }
