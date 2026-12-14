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

# A URL with a scheme (http://, https:\\, ftp://) or a bare //host.
_URL_NETLOC = re.compile(r"(?i)(?:\b(?:https?|ftp):)?(?:[\\/]{2})([^\s'\"/\\?#]+)")
# A schemeless host/path argument of a downloader (curl evil.com/a.exe).
_BARE_HOST_PATH = re.compile(r"(?i)^((?:[a-z0-9-]+\.)+[a-z]{2,})(?::\d+)?/")
_DOWNLOADERS = {"curl", "wget", "iwr", "invoke-webrequest", "irm", "invoke-restmethod", "certutil",
                "bitsadmin", "start-bitstransfer", "aria2c", "axel"}

_ATTACK_TOOLS = {
    "nmap", "masscan", "zmap", "hydra", "medusa", "ncrack", "sqlmap", "msfconsole", "msfvenom",
    "nikto", "wpscan", "gobuster", "dirb", "dirbuster", "ffuf", "wfuzz", "hping3", "bettercap",
    "ettercap", "aircrack-ng", "responder", "crackmapexec", "netexec", "nxc", "commix", "searchsploit",
    "arpspoof", "slowloris", "thc-ssl-dos",
}
# A command segment whose program only installs, removes or looks something up:
# naming an attack tool there does not run it.
_LOOKUP_PROGRAMS = {"apt", "apt-get", "apt-cache", "aptitude", "dpkg", "pip", "pip3", "pipx", "npm", "yarn",
                    "winget", "choco", "snap", "brew", "which", "whereis", "man", "type", "ls", "dir", "cat",
                    "echo", "stat", "readlink"}
_PREFIXES = {"sudo", "doas", "env", "nohup", "time"}
_SEGMENT_SPLIT = re.compile(r"[;&|\n`]|\$\(")
_TOKEN_SPLIT = re.compile(r"[\s()]+")


def _program(token: str) -> str:
    name = token.strip("'\"").replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def _host_of(netloc: str) -> str:
    host = netloc.rsplit("@", 1)[-1]            # user:pass@host
    host = re.sub(r":\d*$", "", host)           # :port
    return host.lower().rstrip(".")


def is_trusted_host(host: str) -> bool:
    host = (host or "").strip().lower().rstrip(".")
    if host in TRUSTED_HOSTS:
        return True
    if any(host == d or host.endswith("." + d) for d in _ANYONE_UPLOADS):
        return False
    return any(host == d or host.endswith("." + d) for d in TRUSTED_DOMAINS)


def _hosts_in(text: str) -> list[str]:
    hosts = [_host_of(m) for m in _URL_NETLOC.findall(text)]
    for segment in _SEGMENT_SPLIT.split(text):
        tokens = [t.strip("'\"") for t in _TOKEN_SPLIT.split(segment) if t]
        if not any(_program(t) in _DOWNLOADERS for t in tokens):
            continue
        for token in tokens:
            m = _BARE_HOST_PATH.match(token)
            if m and not token.startswith("-"):
                hosts.append(m.group(1).lower())
    return [h for h in hosts if h]


def untrusted_hosts(command: str) -> list[str]:
    """Hosts in the command's URLs (or downloader arguments) that are not trusted sources."""
    found = []
    for text in variants(command or ""):
        for host in _hosts_in(text):
            if not is_trusted_host(host) and host not in found:
                found.append(host)
    return found


def attack_tool(command: str) -> str | None:
    """The attack tool the command runs, if any: its name as a word anywhere
    (behind bash -c, cmd /c, sudo -u, timeout, xargs, a full path...), unless
    the segment's program only installs or looks it up (apt install nmap)."""
    for text in variants(command or ""):
        for segment in _SEGMENT_SPLIT.split(text):
            tokens = [t for t in _TOKEN_SPLIT.split(segment) if t]
            programs = [_program(t) for t in tokens]
            hits = [p for p in programs if p in _ATTACK_TOOLS]
            if not hits:
                continue
            first = next((p for p in programs if p not in _PREFIXES and not p.startswith("-")), "")
            if first in _LOOKUP_PROGRAMS:
                continue
            return hits[0]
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
