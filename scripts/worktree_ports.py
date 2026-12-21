"""Allocate local service ports while the caller holds the repository lock."""

import errno
import os
import re
import socket
import tempfile
from contextlib import ExitStack
from pathlib import Path

FIRST_PORT = {"POSTGRES_PORT": 55432, "DJANGO_PORT": 8001}
ASSIGNMENT = re.compile(rb"\s*(?:export\s+)?(POSTGRES_PORT|DJANGO_PORT)\s*=(.*)")
PORT_VALUE = re.compile(rb"""\s*(?P<quote>["']?)([0-9]{1,5})(?P=quote)\s*(?:#.*)?""")


def _read_env(path: Path) -> tuple[bytes, dict[str, int]]:
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return b"", {}

    ports = {}
    for line in content.splitlines():
        assignment = ASSIGNMENT.fullmatch(line)
        if assignment is None:
            continue
        key = assignment[1].decode("ascii")
        value = PORT_VALUE.fullmatch(assignment[2])
        if value is None or not 1 <= (port := int(value[2])) <= 65535:
            raise ValueError(f"{path}: {key} must be a port number from 1 to 65535")
        if key in ports and ports[key] != port:
            raise ValueError(f"{path}: conflicting assignments for {key}")
        ports[key] = port
    return content, ports


def _reserve_port(start: int, used: set[int], sockets: ExitStack) -> int:
    sock = sockets.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
    for port in range(start, 65536):
        if port in used:
            continue
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
        else:
            return port
    raise RuntimeError(f"No free loopback port from {start} to 65535")


def prepare_ports(target: Path, worktrees: list[Path]) -> None:
    """Keep existing assignments and record missing ones in the worktree's .env."""
    target = target.resolve()
    path = target / ".env"
    if path.is_symlink():
        raise ValueError(f"{path}: expected a worktree-local file")
    content, ports = _read_env(path)
    used = set()
    for tree in worktrees:
        if tree.resolve() != target:
            _, other = _read_env(tree / ".env")
            used.update(other.values())

    if len(set(ports.values())) != len(ports) or used.intersection(ports.values()):
        raise ValueError(f"{path}: an assigned port is shared with another service")
    if ports.keys() == FIRST_PORT.keys():
        return

    used.update(ports.values())
    newline = b"\r\n" if b"\r\n" in content else b"\n"
    if content and not content.endswith(b"\n"):
        content += newline
    with ExitStack() as sockets:
        for key, start in FIRST_PORT.items():
            if key not in ports:
                ports[key] = _reserve_port(start, used, sockets)
                used.add(ports[key])
                content += f"{key}={ports[key]}".encode("ascii") + newline

        with tempfile.NamedTemporaryFile(dir=target, delete=False) as tmp:
            sockets.callback(Path(tmp.name).unlink, missing_ok=True)
            tmp.write(content)
            if path.exists():
                os.fchmod(tmp.fileno(), path.stat().st_mode & 0o777)
        os.replace(tmp.name, path)
