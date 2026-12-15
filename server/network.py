"""Bounded collector for operator-approved public HTTPS endpoints."""

import asyncio
import ipaddress
import os
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx
from protego import Protego

AGENT = "Notibond"


def public(url):
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or not p.hostname
        or p.username
        or p.password
        or p.port not in (None, 443)
        or "\\" in url
        or any(x.isspace() for x in url)
    ):
        raise ValueError("Requires a public HTTPS URL on port 443")
    return p.hostname


def addresses(host):
    ips = [a[4][0] for a in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    if not ips or not all(
        ipaddress.ip_address(ip).is_global and not ipaddress.ip_address(ip).is_multicast
        for ip in ips
    ):
        raise ValueError("Private or special-use address")
    return ips


class Collector:
    def __init__(self):
        self.http = httpx.AsyncClient(
            headers={
                "User-Agent": os.getenv("COLLECTOR_AGENT", "Notibond/1.0 (RSS reader)")
            },
            timeout=12,
        )
        self.robots = {}
        self.locks = {}
        self.next = {}

    async def read(self, url, headers=None, limit=4000000):
        host = public(url)
        ips = await asyncio.to_thread(addresses, host)
        # Direct connections pin DNS, trusted outbound proxies resolve hosts themselves.
        request = self.http.build_request("GET", url, headers=headers or {})
        if not (
            os.getenv("HTTPS_PROXY")
            or os.getenv("https_proxy")
            or os.getenv("ALL_PROXY")
        ):
            request.url = request.url.copy_with(host=ips[0])
            request.extensions["sni_hostname"] = host
            request.headers["Host"] = host
        res = await self.http.send(request, stream=True)
        try:
            body = bytearray()
            async for part in res.aiter_bytes(chunk_size=32768):
                if len(body) + len(part) > limit:
                    raise ValueError("Resource exceeds byte limit")
                body.extend(part)
            return res.status_code, res.headers, bytes(body)
        finally:
            await res.aclose()

    async def get(self, url, headers=None):
        for _ in range(5):
            host = public(url)
            async with self.locks.setdefault(host, asyncio.Lock()):
                if host not in self.robots or self.robots[host][0] < time.time():
                    path = f"https://{host}/robots.txt"
                    for _ in range(4):
                        status, hd, raw = await self.read(path, limit=1000000)
                        if status not in (301, 302, 303, 307, 308):
                            break
                        path = urljoin(path, hd["location"])
                    if status not in (200, 404, 410):
                        raise ValueError(f"Robots HTTP {status}")
                    self.robots[host] = (
                        time.time() + 21600,
                        Protego.parse(
                            raw.decode(errors="ignore") if status == 200 else ""
                        ),
                    )
                rules = self.robots[host][1]
                if not rules.can_fetch(url, AGENT):
                    raise ValueError("Restricted by robots.txt")
                await asyncio.sleep(max(0, self.next.get(host, 0) - time.time()))
                self.next[host] = time.time() + max(2, rules.crawl_delay(AGENT) or 0)
                status, hd, raw = await self.read(url, headers)
                if status in (301, 302, 303, 307, 308):
                    url = urljoin(url, hd["location"])
                    headers = {}
                    continue
                if status not in (200, 304):
                    err = ValueError(f"HTTP {status}")
                    err.retry = hd.get("retry-after", "")
                    raise err
                return status, hd, raw
        raise ValueError("Too many redirects")
