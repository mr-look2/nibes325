/* Outdoor-unit defrost observations and the pump's own countdown. */
(function () {
  "use strict";
  const NP = (window.NibePilot = window.NibePilot || {});

  NP.renderDefrostInfo = function renderDefrostInfo() {
    const { state, escapeHtml } = NP;
    const card = document.getElementById("defrostCard");
    if (!card) return;
    const cfg = state.config || {};
    const visible = (cfg.pump_profile || {}).pump_type === "air_water";
    card.style.display = visible ? "" : "none";
    if (!visible) return;
    const en = state.lang === "en";
    const tr = (sv, english) => en ? english : sv;
    const data = (state.telemetry || {}).defrost || {};
    const mapped = cfg.entities || {};
    const fresh = typeof data.observed_at === "number" && Math.abs(Date.now() / 1000 - data.observed_at) <= 180;
    const current = fresh ? data.state : null;
    const active = current === "active" || current === "passive";
    const status = current === "active" ? tr("Pågår · aktiv", "In progress · active")
      : current === "passive" ? tr("Pågår · passiv", "In progress · passive")
      : current === "off" ? tr("Nej", "No") : tr("Okänd", "Unknown");
    const dateTime = (ts, onlyTime = false) => {
      if (typeof ts !== "number" || !Number.isFinite(ts)) return "—";
      const options = { hour: "2-digit", minute: "2-digit", timeZone: (cfg.location || {}).time_zone || undefined };
      if (!onlyTime) Object.assign(options, { day: "numeric", month: "short" });
      return new Date(ts * 1000).toLocaleString(en ? "en-GB" : "sv-SE", options);
    };
    const missing = data.last_complete === false
      ? tr("Ofullständig avläsning", "Incomplete observations")
      : tr("Ej registrerad ännu", "Not recorded yet");
    const last = data.last_finished_at == null ? missing : dateTime(data.last_finished_at);
    const duration = typeof data.last_duration_seconds === "number" && Number.isFinite(data.last_duration_seconds)
      ? `${tr("ca", "about")} ${(data.last_duration_seconds / 60).toLocaleString(en ? "en-GB" : "sv-SE", { maximumFractionDigits: 1 })} min`
      : missing;
    const next = fresh && typeof data.next_minutes === "number" && Number.isFinite(data.next_minutes) && !active
      ? `${tr("Om", "In")} ${data.next_minutes.toLocaleString(en ? "en-GB" : "sv-SE", { maximumFractionDigits: 1 })} min (${dateTime(data.observed_at + data.next_minutes * 60, true)})`
      : active ? tr("Avfrostning pågår", "Defrost in progress")
      : tr("Ingen tidsuppgift", "No time reported");
    const tiles = [
      [tr("Avfrostar nu", "Defrosting now"), status],
      [tr("Senast avslutad (observerad)", "Last ended (observed)"), last],
      [tr("Senaste varaktighet", "Last duration"), duration],
      [tr("Nästa, enligt pumpen", "Next, reported by pump"), next],
    ];
    document.getElementById("defrostTitle").textContent = tr("Avfrostning · Utedel", "Defrost · Outdoor unit");
    document.getElementById("defrostGrid").innerHTML = tiles.map(([label, value], i) =>
      `<div class="kpi-box"${i === 0 && active ? ' style="border-color: var(--sch-accent);"' : ""}><div class="kpi-label">${escapeHtml(label)}</div><div style="font-size: 18px; font-weight: 700;">${escapeHtml(value)}</div></div>`
    ).join("");
    let note = tr("Tider registreras från avläsningarna här och är ungefärliga. Pumpens tidsuppgift kan ändras.",
      "Times are recorded from observations here and are approximate. The pump's countdown may change.");
    if (!mapped.defrost_state) note = tr(
      "Välj avfrostningsstatus (31806) under System & Entiteter. Tid till avfrostning (30408) är valfri.",
      "Map defrost status (31806) in System & Entities. Time to defrost (30408) is optional.");
    if (data.storage_error) note = tr("Avfrostningshistoriken kunde inte sparas. Kontrollera tilläggets logg.",
      "Defrost history could not be saved. Check the app log.");
    document.getElementById("defrostNote").textContent = note;
  };
})();
