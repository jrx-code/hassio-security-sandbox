"""Trusted remote inventory sources configured by the add-on administrator."""
import asyncio
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from app.report.components import repository_key
from app.scanner.hacs_list import fetch_installed_hacs


def configured_instances():
    raw = os.getenv("SANDBOX_REMOTE_INSTANCES")
    if raw is not None:
        entries = json.loads(raw)
    else:
        options = Path("/data/options.json")
        entries = json.loads(options.read_text()).get("remote_instances", []) if options.exists() else []
    sources = {}
    for entry in entries:
        name, url, token = entry["name"], entry["url"], entry["token"]
        parsed = urlsplit(url)
        if not (re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name) and name not in sources
                and parsed.scheme == "https" and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.query and not parsed.fragment and token):
            raise ValueError("Invalid or duplicate remote instance configuration")
        sources[name] = (url.rstrip("/"), token)
    return sources


async def inventory(instance):
    url, token = configured_instances()[instance]
    async with asyncio.timeout(15):
        return await fetch_installed_hacs(url, token, raise_on_error=True)


def scannable(entry):
    repo = repository_key(entry.get("repository", ""))
    version = entry.get("installed_version") or ""
    if not repo or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}", version) or ".." in version:
        return None
    return {"url": f"https://github.com/{repo}.git", "name": entry.get("name") or repo,
            "revision": version}
