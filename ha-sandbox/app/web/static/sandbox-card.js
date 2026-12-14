// Home Assistant dashboard card. All scan data stays behind the add-on ingress.
async function ingressJson(ha, addon, path) {
  const {ingress_url} = await ha.callWS({type: "supervisor/ingress/info", slug: addon});
  const base = (ingress_url || "").replace(/\/+$/, "");
  if (!base.startsWith("/api/hassio_ingress/")) throw new Error("Ingress unavailable");
  const get = () => fetch(base + path, {cache: "no-store"});
  let response = await get();
  if ([401, 403].includes(response.status)) {
    const {session} = await ha.callWS({type: "supervisor/ingress/session", slug: addon});
    document.cookie = "ingress_session=" + encodeURIComponent(session) +
      ";path=/api/hassio_ingress/;SameSite=Strict" + (location.protocol === "https:" ? ";Secure" : "");
    response = await get();
  }
  return {base, response};
}

class SandboxSummaryCard extends HTMLElement {
  setConfig(config) {
    if (!config.addon) throw new Error("Set addon to the installed Sandbox add-on slug.");
    this.addon = config.addon;
    this.renderKey = "";
    this.refresh();
  }
  set hass(value) {
    this.ha = value;
    if (!this.renderKey) this.refresh();
  }
  connectedCallback() {
    this.refresh();
    clearInterval(this.timer);
    this.timer = setInterval(() => this.refresh(), 30000);
  }
  disconnectedCallback() {
    clearInterval(this.timer);
  }
  async refresh() {
    if (!this.isConnected || !this.ha || !this.addon || this.busy) return;
    this.busy = true;
    const addon = this.addon;
    try {
      let {base, response} = await ingressJson(this.ha, addon, "/api/installed-scores");
      const inventoryUnavailable = response.status === 503;
      if (inventoryUnavailable) {
        response = await fetch(base + "/api/component-scores", {cache: "no-store"});
      }
      if (!response.ok) throw new Error("Unable to read HACS inventory (" + response.status + ")");
      const scores = await response.json();
      const key = JSON.stringify([base, inventoryUnavailable, scores]);
      if (addon !== this.addon || key === this.renderKey) return;
      const card = document.createElement("ha-card");
      card.header = "Component security";
      if (inventoryUnavailable) {
        const note = document.createElement("p");
        note.textContent = "HACS inventory unavailable. Showing completed local scans.";
        card.append(note);
      }
      const list = document.createElement("ul");
      for (const [repo, value] of Object.entries(scores)) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        if (value.id) a.href = base + "/api/report/" + encodeURIComponent(value.id) + "/html";
        a.target = "_blank";
        a.rel = "noopener";
        a.textContent = value.name || repo;
        const badge = document.createElement("b");
        badge.style.color = {SAFE: "#2e8540", CAUTION: "#996000", DANGER: "#c33"}[value.score_label] || "inherit";
        badge.textContent = (value.ai_score ?? "Unscored") + (value.ai_score == null ? "" : "/10");
        li.append(a, " · ", badge, value.completed_at ? " · " + new Date(value.completed_at).toLocaleString() : " · Not scanned");
        list.append(li);
      }
      if (!list.childElementCount) list.textContent = inventoryUnavailable ? "No completed scans." : "No installed HACS components.";
      card.append(list);
      this.replaceChildren(card);
      this.renderKey = key;
    } catch (error) {
      this.textContent = "Sandbox: " + error.message;
      this.renderKey = "error";
    } finally {
      this.busy = false;
    }
  }
}
if (!customElements.get("sandbox-summary-card")) customElements.define("sandbox-summary-card", SandboxSummaryCard);

// Optional HACS repository detail badge. Enable with ?addon=<slug> on the module URL.
const badgeAddon = new URL(import.meta.url).searchParams.get("addon");
if (badgeAddon) {
  let generation = 0;
  let badge;
  async function updateBadge() {
    const ticket = ++generation;
    badge?.remove();
    const match = /^\/hacs\/repository\/(\d+)\/?$/.exec(location.pathname);
    if (!match) return;
    const ha = document.querySelector("home-assistant")?.hass;
    if (!ha) return;
    try {
      const repository = await ha.callWS({type: "hacs/repository/info", repository_id: match[1]});
      if (!repository.full_name) return;
      const {base, response} = await ingressJson(ha, badgeAddon,
        "/api/component-scores?repository=" + encodeURIComponent(repository.full_name));
      if (!response.ok && response.status !== 404) return;
      const score = response.ok ? await response.json() : null;
      if (ticket !== generation || location.pathname.split("/")[3] !== match[1]) return;
      badge = document.createElement(score ? "a" : "span");
      if (score) {
        badge.href = base + "/api/report/" + encodeURIComponent(score.id) + "/html";
        badge.target = "_blank";
        badge.rel = "noopener";
      }
      const rating = {SAFE: "Safe", CAUTION: "Warning", DANGER: "Critical"}[score?.score_label];
      badge.textContent = rating ? "Sandbox: " + rating + " · " + score.ai_score + "/10" : "Sandbox: Unrated";
      const installed = repository.installed && repository.installed_version;
      if (installed && typeof score?.requested_revision === "string" && installed === score.requested_revision) {
        const commit = /^[0-9a-f]{40}$/i.test(installed);
        badge.append(commit ? " · Verified commit" : " · Installed tag matches scan");
        badge.title = commit ? "This scan used the exact installed Git commit." :
          "This scan used the tag HACS reports as installed.";
      }
      Object.assign(badge.style, {position:"fixed",right:"1rem",bottom:"3rem",zIndex:"5",
        padding:".4rem .8rem",background:"var(--card-background-color, white)",color:"var(--primary-text-color, black)",
        border:"1px solid currentColor",borderRadius:"1rem"});
      document.body.append(badge);
    } catch { /* Leave HACS usable if the optional Sandbox is unavailable. */ }
  }
  window.addEventListener("location-changed", updateBadge);
  window.addEventListener("popstate", updateBadge);
  window.addEventListener("load", updateBadge);
  updateBadge();
}
