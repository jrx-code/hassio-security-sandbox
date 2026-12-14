# HA Security Sandbox

Security scanner for Home Assistant custom components. Analyzes HACS integrations and Lovelace cards for potential security issues using static analysis and AI-powered code review.

## Features

- **Static Analysis** — 5 scanners: Python AST + taint tracking, JavaScript AST (esprima), YAML/Jinja2 patterns, HA API validator, CVE dependency lookup
- **AI Review** — LLM-powered code review via local Ollama or public APIs (OpenRouter, OpenAI) with structured scoring rubric and confidence levels
- **HACS Integration** — Lists installed HACS components for one-click or batch scanning
- **MQTT Reporting** — Publishes scan results to Home Assistant via MQTT auto-discovery (4 sensors)
- **Security Scoring** — 0-10 safety score with SAFE/CAUTION/DANGER classification
- **Report Export** — JSON, CSV, and standalone HTML (print/PDF ready)

## Configuration

### AI Provider

Choose between local Ollama instance or a public API:

- **Ollama** (default) — Set the URL to your Ollama server (e.g., `http://192.168.1.100:11434`)
- **Public API** — Supports OpenRouter and OpenAI-compatible APIs. Requires an API key.

### MQTT

MQTT is auto-configured when the Supervisor MQTT service is available. The add-on publishes:

- `ha_sandbox/status` — current status (idle, scanning, ai_review)
- `ha_sandbox/last_scan` — name of last scanned component
- `ha_sandbox/last_score` — safety score of last scan
- `ha_sandbox/scans_total` — total number of completed scans

### Data Storage

Scan reports, cloned repositories, and the job database are stored in `/share/ha-sandbox/`. This persists across add-on restarts.

## Usage

1. Open the add-on from the HA sidebar (**Security Sandbox**)
2. Enter a GitHub repository URL or select from installed HACS components
3. Click **Scan** — the analysis runs in the background
4. View results in the **Results** tab with detailed findings and AI summary
5. Export reports as CSV or HTML from the report detail view

### Dashboard card and repository scores

Download `sandbox-card.js` from the add-on (or copy `app/web/static/sandbox-card.js`
from this release) into Home Assistant's `config/www/`. Add
`/local/sandbox-card.js` as a JavaScript module in Dashboard resources. Use the
installed add-on slug shown in its Home Assistant URL:

```yaml
type: custom:sandbox-summary-card
addon: YOUR_REPOSITORY_ID_ha_security_sandbox
```

The card uses the viewer's Supervisor ingress access, refreshes every 30 seconds,
and opens each full report. A missing score means the scan was unscored.
`GET /api/component-scores?repository=owner/name` also accepts a GitHub
repository URL. It returns 404 until a completed scan exists.

Reports from this release record the manifest version. The report details compare
the scan with the last completed scan of a different version of the same GitHub
repository. Reports without a version still appear in the summary. With alerts
enabled, the default threshold for a persistent notification is a drop of two
points. Set `regression_alert_drop` in the settings API to change it (zero disables
regression alerts).

### Remote Home Assistant inventories

In add-on configuration add entries to `remote_instances`, each with a unique
lowercase `name`, HTTPS `url` and long-lived HA access `token`. HACS requires
an administrator for its inventory WebSocket command. Trust the server certificate
on the scanner host. In standalone installations supply the same array as JSON in
`SANDBOX_REMOTE_INSTANCES`. Inventory credentials are sent only when authenticating to the configured HTTPS host. The fleet dashboard returns no tokens or host URLs. The Installed HACS
tab lists the configured hosts and their inventory and queues scans against the
installed public GitHub release tag or full commit. Unresolvable revisions fail
the batch item; no default-branch scan is substituted. Scans examine published
source, so local modifications on the remote filesystem are outside their scope.

To show a scan badge on the HACS repository detail page, use the same JavaScript
module as a frontend extra module, with your add-on slug as the URL query
parameter (for example `/local/sandbox-card.js?addon=YOUR_REPOSITORY_ID_ha_security_sandbox`).
The badge uses the local completed scan and links to its report. Unrated means
there is no scored scan. A matching full installed commit and pinned scan earns a Verified commit label. A matching tag is identified separately. These describe the scanned revision.

### Opt-in community ratings

Run the separate service with the scanner image and the command
`uvicorn app.ratings_hub:hub --host 0.0.0.0 --port 8099` (override its entrypoint
for standalone use). Give the hub a persistent `/data` directory and serve it
over HTTPS. Set `SANDBOX_COMMUNITY_REPOSITORIES` to a comma-separated allowlist
of public owner/repository names. Set `SANDBOX_RATINGS_KEYS_FILE` to the path of a
read-only JSON file mapping stable contributor aliases to the SHA-256 digests of
separate random bearer tokens. Generate each token with at least 32 random bytes;
rotate a token by replacing its digest under the same alias. Terminate TLS and
apply request size and rate limits at the reverse proxy.

On a contributing scanner set `community_url`, `community_token` and
`community_repositories` in add-on configuration (or the respective uppercase
`SANDBOX_` environment variables). Sharing is off by default. Explicitly submit
a completed report with the share button in report details, or via
`POST /api/report/{report_id}/share-rating` with `X-Sandbox-Action: share-rating`. Only the
allowlisted repository name, numeric score and recognized finding categories
are sent. The hub replaces that contributor's previous rating for the repository.
Anyone with access to the hub can read counts and averages at
`GET /ratings/{owner}/{repository}`. These are community opinions, aggregated
across versions. No filenames, source code, issue descriptions or HA identifiers
are submitted.
