"""Independent self-hosted community ratings service; it has no scanner routes."""
import hashlib
import hmac
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException

from app.community import CATEGORIES, Rating
from app.report.components import repository_key

hub = FastAPI(title="Sandbox community ratings")


def db():
    path = Path(os.getenv("SANDBOX_RATINGS_DB", "/data/ratings.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS ratings (repository TEXT NOT NULL, contributor TEXT NOT NULL, "
                 "score REAL NOT NULL, categories TEXT NOT NULL, PRIMARY KEY(repository, contributor))")
    return conn


def identity(authorization):
    prefix, _, token = (authorization or "").partition(" ")
    if prefix.lower() != "bearer" or not token:
        raise HTTPException(401, "Contributor credential required")
    digest = hashlib.sha256(token.encode()).hexdigest()
    keys = json.loads(Path(os.environ["SANDBOX_RATINGS_KEYS_FILE"]).read_text())
    for name, key_hash in keys.items():
        if hmac.compare_digest(digest, key_hash):
            return name
    raise HTTPException(403, "Unknown contributor")


def allowed(owner, name):
    key = repository_key(f"{owner}/{name}")
    entries = os.getenv("SANDBOX_COMMUNITY_REPOSITORIES", "").split(",")
    if not key or key not in {repository_key(v.strip()) for v in entries}:
        raise HTTPException(404, "Repository not listed")
    return key


@hub.put("/ratings/{owner}/{name}")
def submit(owner: str, name: str, rating: Rating, authorization: str | None = Header(default=None)):
    contributor = identity(authorization)
    repo = allowed(owner, name)
    if any(c not in CATEGORIES for c in rating.categories):
        raise HTTPException(422, "Unknown finding category")
    with closing(db()) as conn, conn:
        conn.execute("INSERT INTO ratings VALUES(?,?,?,?) ON CONFLICT(repository,contributor) DO UPDATE "
                     "SET score=excluded.score, categories=excluded.categories",
                     (repo, contributor, rating.score, json.dumps(sorted(set(rating.categories)))))
    return {"saved": True}


@hub.get("/ratings/{owner}/{name}")
def summary(owner: str, name: str):
    repo = allowed(owner, name)
    with closing(db()) as conn:
        rows = conn.execute("SELECT score,categories FROM ratings WHERE repository=?", (repo,)).fetchall()
    categories = {}
    for _, values in rows:
        for c in json.loads(values):
            categories[c] = categories.get(c, 0) + 1
    return {"repository": repo, "contributors": len(rows),
            "average_score": round(sum(r[0] for r in rows) / len(rows), 2) if rows else None,
            "category_counts": categories}
