"""Opt-in exchange of aggregate scan metadata with an operator-configured ratings hub."""
import os
from pathlib import Path
import json
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.report.components import repository_key

# Only these category names may leave the scanner; other findings count as "other".
CATEGORIES = {"network", "code_injection", "command_execution", "data_exfiltration",
              "deserialization", "native_code", "tracking", "telemetry", "dependency", "other"}


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    score: float = Field(ge=0, le=10)
    categories: list[str] = Field(max_length=len(CATEGORIES))


def client_config():
    options = Path("/data/options.json")
    data = json.loads(options.read_text()) if options.exists() else {}
    endpoint = os.getenv("SANDBOX_COMMUNITY_URL") or data.get("community_url", "")
    token = os.getenv("SANDBOX_COMMUNITY_TOKEN") or data.get("community_token", "")
    allowed = os.getenv("SANDBOX_COMMUNITY_REPOSITORIES") or data.get("community_repositories", "")
    if not endpoint or not token:
        return None
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Community URL must be an HTTPS origin or base path")
    return endpoint.rstrip("/"), token, {repository_key(s.strip()) for s in allowed.split(",") if s.strip()}


async def share_report(report):
    config = client_config()
    repo = repository_key(report.get("repo_url") or "")
    if not config or not repo or repo not in config[2]:
        raise ValueError("Community sharing is disabled for this repository")
    if report.get("status") != "done" or report.get("ai_score") is None:
        raise ValueError("Only completed and scored reports can be shared")
    categories = {item.get("category") for item in report.get("findings", [])}
    rating = Rating(score=report["ai_score"],
                    categories=sorted({category if category in CATEGORIES else "other" for category in categories}))
    payload = rating.model_dump()
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        response = await client.put(f"{config[0]}/ratings/{repo}", json=payload,
                                    headers={"Authorization": "Bearer " + config[1]})
        response.raise_for_status()
    return {"shared": True}
