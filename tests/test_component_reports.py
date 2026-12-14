from app.report.components import comparison, latest_components, repository_key


def report(version, when, score, findings=()):
    return {"id": when, "version": version, "ai_score": score, "repo_url": "https://github.com/Test/Repo.git",
            "status": "done", "completed_at": when, "findings": findings}


def test_latest_includes_historical_reports_and_preserves_zero():
    older = report(None, "2024", 9)
    newer = report("2", "2025", 0)
    failed = dict(report("3", "2026", None), status="failed")
    assert latest_components([failed, older, newer])["test/repo"]["ai_score"] == 0
    assert latest_components([older])["test/repo"]["version"] is None
    assert repository_key("https://other.invalid/test/repo") is None


def test_comparison_uses_two_distinct_versions_of_same_repo():
    finding = {"category": "network", "file": "a.py", "description": "Connection", "severity": "low"}
    before = report("1", "2024", 8, [finding, finding])
    after = report("2", "2026", 0, [dict(finding, line=4)])
    other = dict(report("3", "2025", 9), repo_url="other/repo")
    result = comparison(after, [before, other, report("2", "2025", 7)])
    assert result["delta"] == -8
    assert len(result["disappeared"]) == 1
    assert not result["appeared"]
    assert comparison(after, [other, report(None, "2024", 9)]) is None


def test_remote_inventory_accepts_only_github_and_specific_revision():
    from app.instances import scannable
    entry = {"repository": "example/Fan", "installed_version": "v1.0"}
    assert scannable(entry)["revision"] == "v1.0"
    assert scannable(dict(entry, repository="https://elsewhere.org/a/b")) is None
    assert scannable(dict(entry, installed_version="")) is None
    assert scannable(dict(entry, installed_version="../main")) is None


def test_community_rating_is_opt_in_and_counted_once(monkeypatch, tmp_path):
    import hashlib
    import json
    from fastapi.testclient import TestClient
    from app.ratings_hub import hub
    client = TestClient(hub)
    keys = tmp_path / "keys.json"
    keys.write_text(json.dumps({"site1": hashlib.sha256(b"example-token").hexdigest()}))
    monkeypatch.setenv("SANDBOX_RATINGS_KEYS_FILE", str(keys))
    monkeypatch.setenv("SANDBOX_RATINGS_DB", str(tmp_path / "ratings.db"))
    monkeypatch.setenv("SANDBOX_COMMUNITY_REPOSITORIES", "owner/repo")
    path = "/ratings/owner/repo"
    payload = {"score": 8, "categories": ["network"]}
    assert client.put(path, json=payload).status_code == 401
    auth = {"Authorization": "Bearer example-token"}
    assert client.put(path, json=dict(payload, filename="private"), headers=auth).status_code == 422
    assert client.put(path, json=payload, headers=auth).status_code == 200
    assert client.put(path, json=dict(payload, score=0), headers=auth).status_code == 200
    assert client.get(path).json() == {"repository": "owner/repo", "average_score": 0,
                                      "contributors": 1, "category_counts": {"network": 1}}


def test_install_tag_is_scanned_even_if_default_branch_moves(tmp_path):
    from git import Repo
    from app.models import ScanJob
    from app.scanner.fetch import clone_repo
    origin = Repo.init(tmp_path / "source")
    file = tmp_path / "source" / "version"
    file.write_text("first")
    origin.index.add(["version"])
    origin.index.commit("version one")
    origin.create_tag("v1.0")
    file.write_text("second")
    origin.index.add(["version"])
    origin.index.commit("version two")
    job = ScanJob(id="pinned", repo_url=str(origin.working_dir), requested_revision="v1.0")
    assert (clone_repo(job) / "version").read_text() == "first"


def test_remote_host_policy_and_private_keys(monkeypatch):
    import json
    import pytest
    from app.instances import configured_instances
    entry = {"name":"lab", "url":"https://ha.example.org", "token":"sensitive"}
    monkeypatch.setenv("SANDBOX_REMOTE_INSTANCES", json.dumps([entry]))
    assert list(configured_instances()) == ["lab"]
    monkeypatch.setenv("SANDBOX_REMOTE_INSTANCES", json.dumps([dict(entry, url="http://ha.example.org")]))
    with pytest.raises(ValueError):
        configured_instances()


def test_version_comparison_persists_between_actual_reports():
    from app.models import ScanJob, ScanStatus, ManifestInfo
    from app.report.generator import generate_report, load_report, load_summaries
    job = ScanJob(id="first", repo_url="https://github.com/Test/Repo.git", status=ScanStatus.DONE,
                  manifest=ManifestInfo(version="1"), ai_score=8)
    generate_report(job)
    changed = job.model_copy(deep=True)
    changed.id = "second"
    changed.manifest.version = "2"
    changed.ai_score = 0
    generate_report(changed)
    assert load_report("second")["comparison"]["delta"] == -8
    assert latest_components(load_summaries())["test/repo"]["id"] == "second"


def test_scanner_submits_only_allowlisted_metadata(_test_dirs, monkeypatch):
    import asyncio
    import json
    from unittest.mock import patch
    import httpx
    import pytest
    from app.community import share_report
    from app.models import ScanJob, ScanStatus
    from app.report.generator import generate_report, load_report
    job = ScanJob(id="rating", repo_url="https://github.com/Test/Repo.git", status=ScanStatus.DONE,
                  ai_score=8, ai_summary="private report notes")
    generate_report(job)
    report = load_report("rating")
    monkeypatch.setenv("SANDBOX_COMMUNITY_URL", "https://hub.example.org")
    monkeypatch.setenv("SANDBOX_COMMUNITY_TOKEN", "test-token")
    monkeypatch.setenv("SANDBOX_COMMUNITY_REPOSITORIES", "test/other")
    with pytest.raises(ValueError):
        asyncio.run(share_report(report))
    monkeypatch.setenv("SANDBOX_COMMUNITY_REPOSITORIES", "test/repo")
    def check_request(request):
        assert request.url.path == "/ratings/test/repo"
        assert request.headers["authorization"] == "Bearer test-token"
        assert json.loads(request.content) == {"score": 8, "categories": []}
        return httpx.Response(200, json={"saved": True})
    client = httpx.AsyncClient(transport=httpx.MockTransport(check_request))
    with patch("app.community.httpx.AsyncClient", return_value=client):
        assert asyncio.run(share_report(report)) == {"shared": True}


def test_remote_scan_uses_inventory_revision_and_does_not_expose_token(monkeypatch):
    import json
    from unittest.mock import patch, AsyncMock
    from fastapi.testclient import TestClient
    from app.main import app
    from app.models import ScanJob, ScanStatus
    monkeypatch.setenv("SANDBOX_REMOTE_INSTANCES", json.dumps([
        {"name": "workshop", "url": "https://workshop.example", "token": "private-token"}]))
    client = TestClient(app)
    assert client.get("/api/instances").json() == ["workshop"]
    entry = {"name":"demo", "repository":"owner/repo", "installed_version":"v1.0"}
    job = ScanJob(repo_url="https://github.com/owner/repo.git", status=ScanStatus.DONE)
    with patch("app.instances.fetch_installed_hacs", new_callable=AsyncMock, return_value=[entry]), \
         patch("app.main.run_scan", new_callable=AsyncMock, return_value=job) as scan:
        url = "/api/instances/workshop"
        assert client.get(url + "/components").json()[0]["version"] == "v1.0"
        assert client.post(url + "/scan").status_code == 400
        batch = client.post(url + "/scan", headers={"X-Sandbox-Action":"scan-instance"}).json()
        scan.assert_awaited_once_with(job.repo_url, "demo", revision="v1.0", source_instance="workshop")
        assert client.get("/api/scan/batch/" + batch["batch_id"]).json()["completed"] == 1
