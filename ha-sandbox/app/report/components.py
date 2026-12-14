"""Public scan summaries and comparisons between scanned component versions."""

import re
from collections import Counter
from urllib.parse import urlsplit


def repository_key(value: str) -> str | None:
    if not isinstance(value, str) or len(value) > 250:
        return None
    try:
        url = urlsplit(value) if value.startswith(("https://", "http://")) else None
    except ValueError:
        return None
    if url and (url.netloc.lower() != "github.com" or url.query or url.fragment):
        return None
    path = (url.path if url else value).strip("/").removesuffix(".git")
    return path.lower() if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*/[a-zA-Z0-9_.-]+", path) and path.split("/")[-1] not in {".", ".."} else None


def latest_components(reports):
    latest = {}
    for report in reports:
        key = repository_key(report.get("repo_url"))
        if not key or report.get("status") != "done":
            continue
        order = (report.get("completed_at") or "", report["id"])
        if key not in latest or order > latest[key][0]:
            latest[key] = (order, {field: report.get(field) for field in
                           ("id", "name", "ai_score", "completed_at", "version", "score_label", "requested_revision")})
    return {key: pair[1] for key, pair in sorted(latest.items())}



def comparison(report, previous_reports):
    key = repository_key(report["repo_url"])
    if not key or not report.get("version"):
        return None
    earlier = [old for old in previous_reports if old.get("status") == "done"
               and old.get("version") and old["version"] != report["version"]
               and old.get("source_instance", "") == report.get("source_instance", "")
               and repository_key(old.get("repo_url", "")) == key
               and old.get("completed_at", "") < report["completed_at"]]
    if not earlier:
        return None
    old = max(earlier, key=lambda r: (r["completed_at"], r["id"]))

    def findings(data):
        return Counter(tuple(str(f.get(k, "")) for k in ("severity", "category", "file", "description"))
                       for f in data.get("findings", []))

    before, after = findings(old), findings(report)
    delta = None
    if old.get("ai_score") is not None and report.get("ai_score") is not None:
        delta = round(report["ai_score"] - old["ai_score"], 2)
    return {"from_version": old["version"], "to_version": report["version"], "delta": delta,
            "appeared": list((after - before).elements()), "disappeared": list((before - after).elements())}
