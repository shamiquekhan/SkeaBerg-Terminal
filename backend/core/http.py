"""HTTP fetching that does not depend on happy IPv6 routing.

``urllib`` picks the first address family the resolver returns. On some hosts
the AAAA path to a CDN edge accepts the TCP connection and then never answers,
so a plain ``urlopen`` hangs until its timeout while ``curl -4`` works. Pinning
the outbound connection to IPv4 keeps archive and feed downloads predictable
without disabling certificate verification.

This is transport hygiene only: callers still set their own User-Agent and
remain responsible for being polite to the source (see the bhavcopy provider).
"""

from __future__ import annotations

import http.client
import socket
import ssl
import urllib.request


class IPv4HTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        infos = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)
        if not infos:
            raise OSError(f"no IPv4 address for {self.host}")
        sock = socket.create_connection(infos[0][4][:2], self.timeout, self.source_address)
        context = self._context or ssl.create_default_context()
        self.sock = context.wrap_socket(sock, server_hostname=self.host)


class IPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):  # type: ignore[no-untyped-def]
        return self.do_open(IPv4HTTPSConnection, req, context=self._context)


_opener = urllib.request.build_opener(IPv4HTTPSHandler)


def open_url(url: str, headers: dict[str, str] | None = None, timeout: float = 30):
    request = urllib.request.Request(url, headers=headers or {})
    return _opener.open(request, timeout=timeout)  # noqa: S310 - https only in practice


def read_url(url: str, headers: dict[str, str] | None = None, timeout: float = 30) -> bytes:
    with open_url(url, headers=headers, timeout=timeout) as response:
        return response.read()
