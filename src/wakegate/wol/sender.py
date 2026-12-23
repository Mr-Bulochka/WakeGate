import socket
from typing import Protocol

from wakegate.domain import Host
from wakegate.wol.packet import magic_packet


class Sender(Protocol):
    def send(self, host: Host) -> None: ...


class RouterSender:
    """Unicast UDP to the router. SO_BROADCAST stays off, so the kernel rejects broadcast destinations."""

    def __init__(self, router_ip: str) -> None:
        self._router_ip = router_ip

    def send(self, host: Host) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.sendto(magic_packet(host.mac), (self._router_ip, host.port))
