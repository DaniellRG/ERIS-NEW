"""
core/security/ssrf.py — Protección contra SSRF (Server-Side Request Forgery) para ERIS.

Modelo: OpenJarvis security/ssrf.py. Bloquea solicitudes a IPs privadas,
endpoints de metadata de cloud, y direcciones IP disfrazadas (decimal,
hex, octal, short-dotted). Fail-closed por defecto.

Uso típico:
    from core.security.ssrf import check_ssrf, is_private_ip

    resultado = check_ssrf("http://169.254.169.254/metadata")
    # resultado → "Blocked host: 169.254.169.254 (cloud metadata endpoint)"

    resultado = check_ssrf("http://localhost:8080/")
    # resultado → "URL resolves to private IP: 127.0.0.1"

    resultado = check_ssrf("https://example.com/")
    # resultado → None (seguro)
"""

from __future__ import annotations

import ipaddress
import os
import socket
from typing import Optional

# Endpoints de metadata de cloud a bloquear
_BLOCKED_HOSTS = frozenset(
    {
        "169.254.169.254",  # AWS/GCP/Azure metadata
        "metadata.google.internal",
        "metadata.google.com",
        "100.100.100.200",  # Alibaba Cloud metadata
    }
)

_BLOCKED_CIDR = [
    ipaddress.ip_network("0.0.0.0/8"),  # red actual — routes to localhost en Linux
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),  # link-local
    # Shared address space (CGNAT). El metadata de Alibaba vive aquí.
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("192.0.0.0/24"),  # asignaciones de protocolo IETF
    ipaddress.ip_network("198.18.0.0/15"),  # benchmarking
    ipaddress.ip_network("224.0.0.0/4"),  # multicast
    ipaddress.ip_network("240.0.0.0/4"),  # reservado (incluye 255.255.255.255)
    ipaddress.ip_network("255.255.255.255/32"),  # broadcast
    ipaddress.ip_network("::/128"),  # IPv6 unspecified
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("64:ff9b:1::/48"),  # traducción de uso local, RFC 8215
    ipaddress.ip_network("fc00::/7"),  # unique local
    ipaddress.ip_network("fe80::/10"),  # link-local v6
    ipaddress.ip_network("ff00::/8"),  # multicast IPv6
]

# IANA lista estos dos endpoints de protocolo anycast como globalmente alcanzables.
_PUBLIC_PROTOCOL_IPS = frozenset(
    ipaddress.ip_address(ip) for ip in ("192.0.0.9", "192.0.0.10")
)


def _embedded_ipv4(addr: ipaddress.IPv6Address) -> Optional[ipaddress.IPv4Address]:
    """Devuelve el IPv4 embebido para direcciones IPv6 especiales."""
    mapped = addr.ipv4_mapped
    if mapped is not None:
        return mapped
    packed = addr.packed
    # NAT64 well-known prefix (RFC 6052): IPv4 en los últimos 32 bits.
    if packed[:12] == bytes.fromhex("0064ff9b0000000000000000"):
        return ipaddress.IPv4Address(packed[12:])
    # 6to4 (RFC 3056): IPv4 en bits 16-47.
    if packed[:2] == b"\x20\x02":
        return ipaddress.IPv4Address(packed[2:6])
    # IPv4-compatible (RFC 4291) — omitir :: y ::1.
    if (
        packed[:12] == b"\x00" * 12
        and addr != ipaddress.IPv6Address("::")
        and addr != ipaddress.IPv6Address("::1")
    ):
        return ipaddress.IPv4Address(packed[12:])
    return None


def is_private_ip(ip_str: str) -> bool:
    """Devuelve True si una dirección IP es privada/reservada."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    # Normalizar IPv4-mapped / IPv4-compatible IPv6 al IPv4 embebido
    if isinstance(addr, ipaddress.IPv6Address):
        embedded = _embedded_ipv4(addr)
        if embedded is not None:
            addr = embedded
    return addr not in _PUBLIC_PROTOCOL_IPS and any(
        addr in net for net in _BLOCKED_CIDR
    )


def check_ssrf(url: str) -> Optional[str]:
    """
    Verifica una URL en busca de vulnerabilidades SSRF.

    Devuelve una descripción del bloqueo si es insegura, o None si es segura.
    Fallo cerrado por defecto: si la DNS no resuelve, se bloquea a menos que
    OPENJARVIS_SSRF_FAIL_OPEN=1.
    """
    return _check_ssrf_python(url)


def _check_ssrf_python(url: str) -> Optional[str]:
    """Implementación pura en Python de la verificación SSRF."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        return "Sin hostname en la URL"

    # Verificar hosts bloqueados
    if hostname in _BLOCKED_HOSTS:
        return f"Host bloqueado: {hostname} (endpoint de metadata de cloud)"

    # Si el hostname es una IP literal, clasificarlo directamente.
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        if isinstance(literal, ipaddress.IPv6Address):
            embedded = _embedded_ipv4(literal)
            if embedded is not None:
                mapped_str = str(embedded)
                if mapped_str in _BLOCKED_HOSTS:
                    return f"Host bloqueado: {mapped_str} (endpoint de metadata de cloud)"
        if is_private_ip(hostname):
            return f"URL resuelve a IP privada: {hostname}"
        return None

    # Detectar IPv4 "disfrazada": decimal, hex, octal, short-dotted.
    disguised = _disguised_ipv4(hostname)
    if disguised is not None:
        disguised_str = str(disguised)
        if disguised_str in _BLOCKED_HOSTS:
            return f"Host bloqueado: {disguised_str} (endpoint de metadata de cloud)"
        if is_private_ip(disguised_str):
            return f"URL resuelve a IP privada: {disguised_str}"
        return None

    # Verificación de resolución DNS
    try:
        resolved = socket.getaddrinfo(
            hostname,
            None,
            socket.AF_UNSPEC,
            socket.SOCK_STREAM,
        )
    except socket.gaierror:
        # Fallo cerrado: un nombre que no resuelve no debe dejarse pasar.
        if os.environ.get("OPENJARVIS_SSRF_FAIL_OPEN", "").lower() in ("1", "true", "yes"):
            return None
        return f"No se pudo resolver el host (bloqueado, fail-closed): {hostname}"

    for _family, _stype, _proto, _canonname, sockaddr in resolved:
        ip = sockaddr[0]
        if is_private_ip(ip):
            return f"URL resuelve a IP privada: {ip}"

    return None  # Seguro


def _disguised_ipv4(host: str) -> Optional[ipaddress.IPv4Address]:
    """
    Devuelve el IPv4 canónico para una forma textual no estándar, o None.

    Usa socket.inet_aton, que acepta decimal (2130706433), hex
    (0x7f000001), octal y short-dotted (127.1).
    """
    try:
        packed = socket.inet_aton(host)
    except OSError:
        return None
    addr = ipaddress.IPv4Address(packed)
    if str(addr) == host:
        return None
    return addr


__all__ = [
    "check_ssrf",
    "is_private_ip",
]
