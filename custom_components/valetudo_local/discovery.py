"""Optional, bounded local IPv4 subnet search (only when the user asks)."""
from __future__ import annotations

import asyncio
from ipaddress import IPv4Address, IPv4Network

from .api import ApiError, AuthenticationError, Client, RobotInfo

PRIVATE = tuple(IPv4Network(s) for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def validated_network(value: str) -> IPv4Network:
    network = IPv4Network(value, strict=False)
    if network.prefixlen < 24 or not any(network.subnet_of(p) for p in PRIVATE):
        raise ValueError("Choose a private IPv4 subnet, /24 or smaller")
    return network


def adapter_networks(adapters: list[dict]) -> list[IPv4Network]:
    networks = set()
    for adapter in adapters:
        if not adapter.get("enabled", True):
            continue
        for ip in adapter.get("ipv4", []):
            try:
                address = IPv4Address(ip["address"])
                prefix = max(24, int(ip["network_prefix"]))
                networks.add(validated_network(f"{address}/{prefix}"))
            except (ValueError, KeyError, TypeError):
                continue
    return sorted(networks)[:4]


async def scan(session, networks: list[IPv4Network]) -> list[tuple[str, RobotInfo | None]]:
    semaphore = asyncio.Semaphore(48)

    async def probe(address):
        url = f"http://{address}"
        async with semaphore:
            client = Client(session, url, timeout=1.5)
            try:
                # The identity route must succeed before probing further endpoints.
                return url, await client.identify()
            except AuthenticationError:
                # A 401 alone does not establish that the device is Valetudo.
                return None
            except ApiError:
                return None

    hosts = sorted({address for network in networks for address in network.hosts()})
    results = await asyncio.gather(*(probe(address) for address in hosts))
    found = {}
    for item in results:
        if item is not None:
            found[item[1].system_id] = item
    return sorted(found.values(), key=lambda item: (item[1].name.lower(), item[0]))
