"""Dual-stack (IPv4 + IPv6) runner for CreatorPilot AI on Windows/macOS/Linux."""

from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path

import uvicorn
from uvicorn.supervisors import ChangeReload

APP_DIR = Path(__file__).resolve().parent


def _bind_sockets(port: int) -> list[socket.socket]:
    """Bind both 127.0.0.1 and ::1 so http://localhost:<port> works over IPv4 and IPv6."""
    sockets: list[socket.socket] = []

    sock_v4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock_v4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock_v4.bind(("127.0.0.1", port))
    sock_v4.listen(128)
    sockets.append(sock_v4)

    try:
        sock_v6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        sock_v6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock_v6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock_v6.bind(("::1", port))
        sock_v6.listen(128)
        sockets.append(sock_v6)
    except OSError:
        # IPv6 loopback may be disabled on some hosts; IPv4 binding still serves requests.
        pass

    return sockets


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CreatorPilot AI with IPv4 + IPv6 loopback.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--no-reload", action="store_true", help="Disable auto-reload.")
    args = parser.parse_args()

    os.chdir(APP_DIR)
    if str(APP_DIR) not in sys.path:
        sys.path.insert(0, str(APP_DIR))

    reload_enabled = not args.no_reload
    config = uvicorn.Config(
        "main:app",
        host="127.0.0.1",
        port=args.port,
        reload=reload_enabled,
        reload_dirs=[str(APP_DIR)] if reload_enabled else None,
    )
    sockets = _bind_sockets(args.port)
    server = uvicorn.Server(config)

    try:
        if reload_enabled:
            ChangeReload(config, target=server.run, sockets=sockets).run()
        else:
            server.run(sockets=sockets)
    finally:
        for sock in sockets:
            try:
                sock.close()
            except OSError:
                pass


if __name__ == "__main__":
    main()
