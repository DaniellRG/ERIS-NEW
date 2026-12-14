"""Rules for commands inside a lab VM that has internet (odd/tasks/eris-vm-lab.md S7).

Inside the lab ERIS may run anything, with two exceptions while the VM has
internet:

* a download by URL must come from a trusted source: the vendor's official
  site or a package registry. Package managers (winget, apt, pip, npm, ...)
  pick their own sources and are always fine.
* attack tools (nmap, hydra, sqlmap, metasploit, ...) only run in the
  isolated mode, where the only reachable machines are the lab's own.

Both are best-effort pattern checks on the command (as written and unmasked).
"""
from __future__ import annotations

import re

from core.shell_unmask import variants

# Official vendor sites and package registries. A host is trusted when it is
# one of these domains or a subdomain of one.
TRUSTED_DOMAINS = (
    # Microsoft / Windows / Visual Studio
    "microsoft.com", "visualstudio.com", "aka.ms",
    # Languages, runtimes and their registries
    "python.org", "pypi.org", "pythonhosted.org", "nodejs.org", "npmjs.org", "npmjs.com", "yarnpkg.com",
    "rust-lang.org", "rustup.rs", "crates.io", "go.dev", "golang.org", "oracle.com", "java.com",
    "adoptium.net", "gradle.org", "php.net", "getcomposer.org", "ruby-lang.org", "rubygems.org",
    "dot.net", "nuget.org",
    # Code hosting (releases of open-source projects)
    "github.com", "githubusercontent.com", "gitlab.com", "git-scm.com",
    # Linux distributions
    "kali.org", "debian.org", "ubuntu.com", "launchpad.net",
    # Well-known applications
    "apache.org", "jetbrains.com", "eclipse.org", "mozilla.org", "mozilla.net", "google.com",
    "brave.com", "discord.com", "videolan.org", "7-zip.org",
    "libreoffice.org", "documentfoundation.org", "docker.com", "postgresql.org", "mysql.com",
    "mariadb.org", "sqlite.org", "nginx.org", "obsproject.com", "gimp.org", "inkscape.org",
    "blender.org", "notepad-plus-plus.org", "curl.se", "openssl.org", "wireshark.org",
    "virtualbox.org", "anaconda.com", "conda.io", "postman.com", "jenkins.io", "zoom.us",
    "slack.com", "spotify.com", "telegram.org", "whatsapp.com", "opera.com", "vivaldi.com",
)

# Exact hosts trusted on a domain that also serves files anyone uploads.
TRUSTED_HOSTS = ("dl.discordapp.net",)
# Never trusted: anyone can upload there (cloud buckets, file shares, shorteners).
_ANYONE_UPLOADS = ("blob.core.windows.net", "storage.googleapis.com", "s3.amazonaws.com", "1drv.ms",
                   "onedrive.live.com", "drive.google.com", "docs.google.com", "cdn.discordapp.com",
                   "sites.google.com", "goo.gl")

_URL_HOST = re.compile(r"(?i)\b(?:https?|ftp)://([^/\s'\"?#:]+)")

_ATTACK_TOOLS = (
    "nmap", "masscan", "zmap", "hydra", "medusa", "ncrack", "sqlmap", "msfconsole", "msfvenom",
    "nikto", "wpscan", "gobuster", "dirb", "dirbuster", "ffuf", "wfuzz", "hping3", "bettercap",
    "ettercap", "aircrack-ng", "responder", "crackmapexec", "netexec", "nxc", "commix", "searchsploit",
    "arpspoof", "slowloris", "thc-ssl-dos",
)
# The tool is what the command runs (start of a command, after a separator or
# sudo/env), not a package name passed to an installer.
_ATTACK_RUN = re.compile(
    r"(?i)(?:^|[;&|(]\s*|\b(?:sudo|doas|env|exec|time|nohup)\s+(?:-\S+\s+)*)(?:\S*/)?("
    + "|".join(re.escape(t) for t in _ATTACK_TOOLS) + r")(?:\.exe)?(?=\s|$|[;&|)])")


def is_trusted_host(host: str) -> bool:
    host = (host or "").strip().lower().rstrip(".")
    if host in TRUSTED_HOSTS:
        return True
    if any(host == d or host.endswith("." + d) for d in _ANYONE_UPLOADS):
        return False
    return any(host == d or host.endswith("." + d) for d in TRUSTED_DOMAINS)


def untrusted_hosts(command: str) -> list[str]:
    """Hosts of the URLs in the command that are not trusted sources."""
    found = []
    for text in variants(command):
        for host in _URL_HOST.findall(text):
            host = host.lower()
            if not is_trusted_host(host) and host not in found:
                found.append(host)
    return found


def attack_tool(command: str) -> str | None:
    """The attack tool the command runs, if any."""
    for text in variants(command):
        m = _ATTACK_RUN.search(text.strip())
        if m:
            return m.group(1).lower()
    return None


def lab_command_rule(command: str, network: str) -> str | None:
    """Why the gate refuses this command in a lab VM with this network mode,
    or None when it may run."""
    if network != "internet" or not isinstance(command, str):
        return None
    tool = attack_tool(command)
    if tool:
        return (f"Herramienta de ataque con internet ({tool}): practicala con la VM en "
                "network='aislada' (sin internet), solo contra las VMs del laboratorio")
    hosts = untrusted_hosts(command)
    if hosts:
        return (f"Descarga desde una fuente no confiable ({', '.join(hosts[:3])}): bajala de la "
                "página oficial del programa o con un gestor de paquetes (winget, apt, pip, npm)")
    return None
