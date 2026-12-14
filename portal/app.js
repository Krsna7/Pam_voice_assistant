// The portal: a plain-JS single page over /api/v1. No framework, no build step. All text from the server is set with
// textContent only, because call summaries and messages come from callers.
(function () {
  "use strict";
  const T = {
    en: { signin: "Sign in", apikey: "Access key", signin_btn: "Sign in", try_demo: "Try the demo with sample data", signout: "Sign out", loading: "Loading…",
      overview: "Overview", calls: "Calls", inbox: "Inbox", bookings: "Bookings", settings: "Settings", quality: "Quality", integrations: "Integrations", data: "Data controls", audit: "Audit log", agency: "Agency",
      definition: "What this means", save: "Save draft", publish: "Publish", discard: "Discard draft", changes: "Changes since the live version", none: "Nothing to publish.",
      versions: "Versions", rollback: "Restore", search: "Search", filter: "Filter", flag_good: "Good", flag_wrong: "Wrong", export: "Download CSV",
      status: "Status", done: "Done", cancel: "Cancel booking", move: "Move", reply: "Reply by text", demo_banner: "Demo mode: sample data, nothing is saved to a server.",
      view_as: "Open client", missed: "Missed or failed calls", value: "Estimated value", preview: "Preview what the assistant is told", err: "Something went wrong" },
    es: { signin: "Iniciar sesión", apikey: "Clave de acceso", signin_btn: "Entrar", try_demo: "Probar la demostración con datos de ejemplo", signout: "Salir", loading: "Cargando…",
      overview: "Resumen", calls: "Llamadas", inbox: "Mensajes", bookings: "Citas", settings: "Ajustes", quality: "Calidad", integrations: "Integraciones", data: "Control de datos", audit: "Registro de auditoría", agency: "Agencia",
      definition: "Qué significa", save: "Guardar borrador", publish: "Publicar", discard: "Descartar borrador", changes: "Cambios respecto a la versión activa", none: "Nada que publicar.",
      versions: "Versiones", rollback: "Restaurar", search: "Buscar", filter: "Filtrar", flag_good: "Bien", flag_wrong: "Mal", export: "Descargar CSV",
      status: "Estado", done: "Hecho", cancel: "Cancelar cita", move: "Mover", reply: "Responder por texto", demo_banner: "Modo demostración: datos de ejemplo, no se guarda nada.",
      view_as: "Abrir cliente", missed: "Llamadas perdidas o fallidas", value: "Valor estimado", preview: "Ver lo que se le indica al asistente", err: "Algo salió mal" },
  };
  let lang = localStorage.getItem("lang") || ((navigator.language || "en").slice(0, 2) === "es" ? "es" : "en");
  const t = (k) => (T[lang] && T[lang][k]) || T.en[k] || k;

  const params = new URLSearchParams(location.search);
  let demo = params.has("demo");
  let key = sessionStorage.getItem("key") || "";
  let viewAs = sessionStorage.getItem("viewAs") || "";
  let me = null;
  let page = "overview";

  const $ = (s) => document.querySelector(s);
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, "");
      else if (v !== false && v != null) el.setAttribute(k, v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return el;
  }
  const say = (m) => { $("#live").textContent = m; };

  async function api(method, path, body, raw) {
    if (demo) { try { return window.FIXTURES.handle(method, path, body); } catch (e) { throw e; } }
    const headers = { Authorization: "Bearer " + key };
    if (viewAs) headers["X-View-As"] = viewAs;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    if (r.status === 401) { signOut(); throw new Error("sign in again"); }
    if (!r.ok) { let m = r.statusText; try { m = (await r.json()).error || (await r.clone().json()).detail || m; } catch (_) {} const e = new Error(m); e.status = r.status; throw e; }
    return raw ? r.text() : r.json();
  }
  const get = (p) => api("GET", p);
  const can = (perm) => me && me.permissions.includes(perm);

  // ---------- small pieces
  const fmtDate = (s) => { try { return new Date(s).toLocaleString(lang); } catch (_) { return s; } };
  function stat(label, value, def) {
    return h("div", { class: "card stat" }, h("small", {}, label), h("b", {}, value), def ? h("div", { class: "def" }, h("span", { class: "sr" }, t("definition") + ": "), def) : null);
  }
  function table(cols, rows) {
    return h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, cols.map((c) => h("th", { scope: "col" }, c.label)))),
      h("tbody", {}, rows.map((r) => h("tr", {}, cols.map((c) => h("td", {}, c.render ? c.render(r) : r[c.key] ?? "")))))));
  }
  const pill = (txt, cls) => h("span", { class: "pill " + (cls || "") }, txt);
  function bars(daily) {
    const max = Math.max(1, ...daily.map((d) => d.calls));
    return h("div", { role: "img", "aria-label": daily.map((d) => d.date + ": " + d.calls).join(", ") }, daily.map((d) =>
      h("div", { class: "row", style: "margin:2px 0;align-items:center" }, h("span", { class: "muted", style: "width:90px" }, d.date), h("div", { class: "bar", style: "width:" + (d.calls / max) * 60 + "%" }), h("span", {}, d.calls))));
  }
  async function guard(fn, okMsg) { try { const r = await fn(); if (okMsg) say(okMsg); return r; } catch (e) { say(t("err") + ": " + e.message); alert(t("err") + ": " + e.message); } }
  function download(name, text) { const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: "text/csv" })), download: name }); document.body.append(a); a.click(); a.remove(); }

  // ---------- pages
  const pages = {
    async overview(v) {
      const [o, alerts, onb] = await Promise.all([get("/api/v1/overview?days=7"), get("/api/v1/alerts"), can("config.read") ? get("/api/v1/onboarding") : null]);
      const d = o.definitions || {};
      v.append(h("h1", {}, t("overview")));
      if (alerts.length) v.append(h("div", { class: "card", role: "region", "aria-label": "Alerts" }, alerts.map((a) => h("p", { class: a.level === "high" || a.level === "urgent" ? "err" : "warn" }, a.text))));
      v.append(h("div", { class: "grid" }, stat("Calls", o.calls, d.calls), stat("Minutes", o.minutes ?? 0),
        stat("Finished without a person", o.containment == null ? "–" : Math.round(o.containment * 100) + "%", d.containment),
        stat("Handed to a person", o.transfer_rate == null ? "–" : Math.round(o.transfer_rate * 100) + "%", d.transfer_rate),
        stat("Reply time", o.avg_latency_s ? o.avg_latency_s + " s" : "–", d.avg_latency_s), stat("Cost per call (estimate)", o.cost_per_call != null ? "$" + o.cost_per_call : "–", d.cost_per_call)));
      if (o.daily && o.daily.length) v.append(h("section", { class: "card" }, h("h2", {}, "Calls per day"), bars(o.daily)));
      if (onb && !onb.ready) v.append(h("section", { class: "card" }, h("h2", {}, "Go-live checklist (" + onb.done + "/" + onb.total + ")"),
        h("ul", {}, onb.steps.map((s) => h("li", {}, (s.done ? "✓ " : "○ ") + s.text)))));
      if (can("analytics.read")) { const val = await get("/api/v1/value?days=30"); v.append(h("section", { class: "card" }, h("h2", {}, t("value")), h("p", {}, "$" + val.estimated_value + " · " + val.bookings + " bookings · " + val.messages + " messages"), h("p", { class: "def" }, val.definition))); }
    },
    async calls(v) {
      v.append(h("h1", {}, t("calls")));
      const q = h("input", { id: "q", type: "search" });
      const oc = h("select", { id: "oc" }, ["", "booked", "message_taken", "transferred", "answered", "no_outcome"].map((o) => h("option", { value: o }, o || "All outcomes")));
      const box = h("div");
      const run = async () => { box.replaceChildren(); const rows = await get("/api/v1/calls?q=" + encodeURIComponent(q.value) + "&outcome=" + oc.value);
        box.append(table([{ label: "When", render: (r) => fmtDate(r.ts) }, { label: "Outcome", key: "outcome" }, { label: "Summary", key: "summary" },
          { label: "Tags", render: (r) => r.tags.map((x) => pill(x)) }, { label: "Review", render: (r) => r.flag ? pill(r.flag, r.flag === "good" ? "good" : "bad") : "" },
          { label: "", render: (r) => h("button", { class: "sec", onclick: () => show(r.room) }, "Open") }], rows)); say(rows.length + " calls"); };
      v.append(h("div", { class: "row" }, h("div", {}, h("label", { for: "q" }, t("search")), q), h("div", {}, h("label", { for: "oc" }, t("filter")), oc), h("button", { class: "primary", onclick: run }, t("filter")),
        can("calls.export") ? h("button", { class: "sec", onclick: async () => download("calls.csv", await api("GET", "/api/v1/export/calls", undefined, true)) }, t("export")) : null), box);
      const detail = h("section", { class: "card", hidden: true, "aria-live": "polite" }); v.append(detail);
      async function show(room) { const c = await get("/api/v1/calls/" + encodeURIComponent(room)); detail.hidden = false; detail.replaceChildren(h("h2", {}, c.summary),
        h("p", { class: "muted" }, fmtDate(c.ts) + " · " + c.outcome + " · " + Math.round((c.duration_s || 0) / 60 * 10) / 10 + " min"),
        h("ol", {}, c.timeline.map((s) => h("li", {}, s.step.replace(/_/g, " ") + (s.detail ? ": " + s.detail : "")))), h("p", { class: "muted" }, c.transcript_note),
        can("calls.flag") ? h("div", { class: "row" }, h("button", { class: "sec", onclick: () => guard(async () => { await api("POST", "/api/v1/calls/" + room + "/flag", { verdict: "good" }); run(); }, t("flag_good")) }, t("flag_good")),
          h("button", { class: "sec danger", onclick: () => guard(async () => { await api("POST", "/api/v1/calls/" + room + "/flag", { verdict: "wrong", note: prompt("What went wrong?") || "" }); run(); }, t("flag_wrong")) }, t("flag_wrong"))) : null); detail.focus?.(); }
      await run();
      const missed = await get("/api/v1/calls/missed");
      v.append(h("section", { class: "card" }, h("h2", {}, t("missed")), missed.length ? table([{ label: "When", render: (r) => fmtDate(r.ts) }, { label: "Why", key: "reason" }, { label: "Summary", key: "summary" }], missed) : h("p", { class: "muted" }, "None.")));
    },
    async inbox(v) {
      v.append(h("h1", {}, t("inbox")));
      const box = h("div"); v.append(box);
      const run = async () => { const rows = await get("/api/v1/messages"); box.replaceChildren(table([{ label: "When", render: (r) => fmtDate(r.ts) }, { label: "From", render: (r) => r.name + " · " + r.callback_number },
        { label: "Message", key: "message" }, { label: t("status"), render: (r) => { const s = h("select", { "aria-label": t("status") }, ["new", "in_progress", "done"].map((o) => h("option", { value: o, selected: o === r.status }, o)));
          s.addEventListener("change", () => guard(() => api("PUT", "/api/v1/messages/" + r.id, { status: s.value }), "Saved")); return can("messages.write") ? s : r.status; } },
        { label: "", render: (r) => can("messages.write") ? h("button", { class: "sec", onclick: () => { const x = prompt(t("reply")); if (x) guard(() => api("POST", "/api/v1/messages/" + r.id + "/reply", { text: x }).then(run), "Sent"); } }, t("reply")) : "" }], rows)); };
      await run();
    },
    async bookings(v) {
      v.append(h("h1", {}, t("bookings")));
      const box = h("div"); v.append(box);
      const run = async () => { const rows = await get("/api/v1/bookings"); box.replaceChildren(table([{ label: "When", render: (r) => fmtDate(r.start) }, { label: "Name", key: "name" }, { label: "Service", key: "service" }, { label: "With", key: "resource" },
        { label: "", render: (r) => can("bookings.write") ? h("span", {}, h("button", { class: "sec", onclick: () => { const x = prompt("New start (YYYY-MM-DDTHH:MM:SS+00:00)", r.start); if (x) guard(() => api("PUT", "/api/v1/bookings/" + r.id, { start: x }).then(run), "Saved"); } }, t("move")), " ",
          h("button", { class: "sec danger", onclick: () => confirm(t("cancel") + "?") && guard(() => api("DELETE", "/api/v1/bookings/" + r.id).then(run), "Cancelled") }, t("cancel"))) : "" }], rows)); };
      await run();
      const w = await get("/api/v1/waitlist");
      v.append(h("section", { class: "card" }, h("h2", {}, "Waitlist"), w.length ? table([{ label: "Name", key: "name" }, { label: "Service", key: "service" }, { label: "Wants", key: "when" }, { label: "Phone", key: "phone" }], w) : h("p", { class: "muted" }, "Empty.")));
    },
    async settings(v) {
      v.append(h("h1", {}, t("settings")));
      const [cfg, diff, vers] = await Promise.all([get("/api/v1/config"), get("/api/v1/config-diff"), get("/api/v1/config-versions")]);
      if (demo) v.append(h("div", { class: "banner" }, t("demo_banner")));
      const sections = Array.isArray(cfg.editable) ? cfg.editable : Object.keys(cfg.draft);
      const sel = h("select", { id: "sec" }, sections.filter((s) => s in cfg.draft).map((s) => h("option", { value: s }, s)));
      const ta = h("textarea", { id: "json", "aria-label": "Section as JSON", spellcheck: "false" });
      const load = () => { ta.value = JSON.stringify(cfg.draft[sel.value], null, 2); }; sel.addEventListener("change", load); load();
      v.append(h("section", { class: "card" }, h("div", { class: "row" }, h("div", {}, h("label", { for: "sec" }, "Section"), sel)), ta,
        h("div", { class: "row" }, h("button", { class: "primary", onclick: () => { let val; try { val = JSON.parse(ta.value); } catch (e) { return alert("That is not valid JSON: " + e.message); } guard(async () => { await api("PUT", "/api/v1/config/" + sel.value, { value: val }); render(); }, "Draft saved"); } }, t("save")),
          h("button", { class: "sec", onclick: () => guard(async () => { await api("DELETE", "/api/v1/config/draft"); render(); }) }, t("discard")))));
      v.append(h("section", { class: "card" }, h("h2", {}, t("changes")), diff.length ? table([{ label: "Setting", key: "path" }, { label: "Now live", render: (r) => h("span", { class: "diffold" }, JSON.stringify(r.was)) }, { label: "After publishing", render: (r) => h("span", { class: "diffnew" }, JSON.stringify(r.now)) }], diff) : h("p", { class: "muted" }, t("none")),
        diff.length && can("config.publish") ? h("div", { class: "row" }, h("div", {}, h("label", { for: "note" }, "Note"), h("input", { id: "note" })), h("button", { class: "primary", onclick: () => guard(async () => { await api("POST", "/api/v1/config-publish", { note: $("#note").value }); render(); }, "Published") }, t("publish"))) : null));
      v.append(h("section", { class: "card" }, h("h2", {}, t("versions")), table([{ label: "Version", key: "version" }, { label: "When", render: (r) => fmtDate(r.at) }, { label: "By", key: "by" }, { label: "Note", key: "note" },
        { label: "", render: (r) => can("config.publish") ? h("button", { class: "sec", onclick: () => confirm(t("rollback") + " v" + r.version + "?") && guard(async () => { await api("POST", "/api/v1/config-rollback/" + r.version); render(); }, "Restored") }, t("rollback")) : "" }], vers)));
      const pv = h("pre", { hidden: true });
      v.append(h("section", { class: "card" }, h("h2", {}, t("preview")), h("button", { class: "sec", onclick: () => guard(async () => { const p = await get("/api/v1/config-preview"); pv.hidden = false; pv.textContent = "Opening: " + p.opening + "\n\nTools: " + p.tools.join(", ") + "\n\n" + p.instructions + (p.lint.length ? "\n\nChecks:\n" + p.lint.map((l) => "- " + (l.message || l.text || JSON.stringify(l))).join("\n") : ""); }) }, t("preview")), pv));
      const cand = await get("/api/v1/knowledge/candidates");
      const txt = h("textarea", { id: "kb", "aria-label": "Paste your FAQ text", placeholder: "Q: Do you take walk-ins?\nA: Yes, weekday mornings." });
      v.append(h("section", { class: "card" }, h("h2", {}, "Knowledge"), h("p", { class: "muted" }, "Paste text or a public page address. Each answer waits here for you to approve it; nothing goes live until you publish."), txt,
        h("div", { class: "row" }, h("button", { class: "sec", onclick: () => guard(async () => { const r = await api("POST", "/api/v1/knowledge/ingest", { text: txt.value }); say(r.added + " found"); render(); }) }, "Find answers")),
        cand.filter((c) => c.status === "pending").map((c) => h("div", { class: "card" }, h("b", {}, c.question), h("p", {}, c.answer), h("div", { class: "row" },
          h("button", { class: "primary", onclick: () => guard(async () => { await api("POST", "/api/v1/knowledge/candidates/" + c.id, { decision: "approve" }); render(); }) }, "Approve"),
          h("button", { class: "sec", onclick: () => guard(async () => { await api("POST", "/api/v1/knowledge/candidates/" + c.id, { decision: "reject" }); render(); }) }, "Reject"))))));
    },
    async quality(v) {
      const q = await get("/api/v1/quality?days=14");
      v.append(h("h1", {}, t("quality")), h("div", { class: "grid" }, stat("Frustrated callers", q.frustrated), stat("Flagged by staff", q.flagged)), h("p", { class: "def" }, q.definition),
        h("section", { class: "card" }, h("h2", {}, "Tags"), Object.entries(q.tags).map(([k, n]) => pill(k + " · " + n))),
        h("section", { class: "card" }, h("h2", {}, "Calls to review"), q.review_queue.length ? table([{ label: "When", render: (r) => fmtDate(r.ts) }, { label: "Summary", key: "summary" }, { label: "Tags", render: (r) => r.tags.map((x) => pill(x)) }], q.review_queue) : h("p", { class: "muted" }, "Nothing to review.")));
    },
    async integrations(v) {
      const [ints, nums] = await Promise.all([get("/api/v1/integrations"), get("/api/v1/numbers")]);
      v.append(h("h1", {}, t("integrations")), table([{ label: "Connector", key: "kind" }, { label: "Provider", key: "provider" }, { label: "Status", render: (r) => pill(r.status, r.status === "configured" ? "good" : r.status === "missing_settings" ? "bad" : "") },
        { label: "Notes", render: (r) => (r.missing.length ? "Missing: " + r.missing.join(", ") + ". " : "") + r.note }], ints),
        h("h2", {}, "Phone numbers"), table([{ label: "Number", key: "number" }, { label: "Reaches this assistant", render: (r) => r.routes_here ? "yes" : "no" }], nums.numbers),
        h("h2", {}, "Teams"), table([{ label: "Team", key: "label" }, { label: "Number set", render: (r) => r.number_set ? "yes" : "NO" }, { label: "Open now", render: (r) => r.open_now ? "yes" : "no" }], nums.teams), h("p", { class: "muted" }, nums.test_call));
    },
    async data(v) {
      const r = await get("/api/v1/data/retention");
      v.append(h("h1", {}, t("data")), h("p", { class: "muted" }, "How long each kind of record is kept, in days. 0 means it is not kept at all."));
      const f = h("form", { class: "card" }, Object.keys(r).map((k) => h("div", {}, h("label", { for: "r_" + k }, k.replace(/_/g, " ")), h("input", { id: "r_" + k, type: "number", min: "0", value: r[k] }))),
        can("retention.edit") ? h("div", { class: "row" }, h("button", { type: "submit" }, t("save"))) : null);
      f.addEventListener("submit", (e) => { e.preventDefault(); const b = {}; Object.keys(r).forEach((k) => (b[k] = +$("#r_" + k).value)); guard(() => api("PUT", "/api/v1/data/retention", b), "Saved as a draft: publish it in Settings"); });
      v.append(f);
      if (can("data.export")) {
        const n = h("input", { id: "num", type: "tel", autocomplete: "off" }); const out = h("pre", { hidden: true });
        v.append(h("section", { class: "card" }, h("h2", {}, "One caller's data"), h("label", { for: "num" }, "Phone number (with country code)"), n, h("div", { class: "row", style: "margin-top:8px" },
          h("button", { class: "sec", onclick: () => guard(async () => { out.hidden = false; out.textContent = JSON.stringify(await api("POST", "/api/v1/data/export-caller", { number: n.value }), null, 2); }) }, "Export"),
          can("data.erase") ? h("button", { class: "sec danger", onclick: () => confirm("Erase everything stored about this caller?") && guard(async () => { out.hidden = false; out.textContent = JSON.stringify(await api("POST", "/api/v1/data/erase-caller", { number: n.value }), null, 2); }) }, "Erase") : null), out,
          h("p", { class: "def" }, "Erasing keeps the do-not-call entry and the consent proof, which the law requires. Every export and erase is written to the audit log.")));
      }
      if (can("billing.read")) { const [u, inv] = await Promise.all([get("/api/v1/billing/usage"), get("/api/v1/billing/invoice")]);
        v.append(h("section", { class: "card" }, h("h2", {}, "Usage and invoice, " + u.month), h("p", {}, u.calls + " calls · " + u.minutes + " minutes"), h("p", { class: "def" }, u.definition),
          table([{ label: "Item", key: "item" }, { label: "Amount", render: (r) => "$" + r.amount }], inv.lines), h("p", {}, h("b", {}, "Total $" + inv.total)), h("p", { class: "def" }, inv.note))); }
    },
    async audit(v) {
      const rows = await get("/api/v1/audit");
      v.append(h("h1", {}, t("audit")), table([{ label: "When", render: (r) => fmtDate(r.ts) }, { label: "Who", key: "actor" }, { label: "What", key: "resource" }, { label: "Detail", key: "detail" }], rows));
    },
    async agency(v) {
      const rows = await get("/api/v1/agency/clients");
      v.append(h("h1", {}, t("agency")), table([{ label: "Client", key: "name" }, { label: "Calls (7 d)", key: "calls" }, { label: "Minutes", key: "minutes" }, { label: "Plan", key: "plan" },
        { label: "Tests", render: (r) => r.eval && r.eval.total ? r.eval.passed + "/" + r.eval.total : "–" }, { label: "Health", render: (r) => pill(r.health, r.health === "ok" ? "good" : "bad") }, { label: "Alerts", render: (r) => r.alerts.join(", ") },
        { label: "", render: (r) => h("button", { class: "sec", onclick: () => { viewAs = r.tenant; sessionStorage.setItem("viewAs", viewAs); page = "overview"; boot(); } }, t("view_as")) }], rows));
    },
  };

  const NAV = ["overview", "calls", "inbox", "bookings", "settings", "quality", "integrations", "data", "audit"];
  function drawNav() {
    const nav = $("#nav"); nav.hidden = false; nav.replaceChildren();
    const items = me.role === "agency_admin" && !viewAs ? ["agency"] : NAV.concat(me.role === "agency_admin" ? ["agency"] : []);
    items.forEach((p) => nav.append(h("button", { type: "button", "aria-current": p === page ? "page" : null, onclick: () => { page = p; render(); drawNav(); } }, t(p))));
    if (viewAs) nav.append(h("button", { type: "button", onclick: () => { viewAs = ""; sessionStorage.removeItem("viewAs"); page = "agency"; boot(); } }, "← " + t("agency")));
  }
  async function render() {
    const v = $("#view"); v.replaceChildren(h("p", { class: "muted" }, t("loading")));
    const fresh = h("div");
    try { await pages[page](fresh); } catch (e) { fresh.replaceChildren(h("p", { class: "err", role: "alert" }, t("err") + ": " + e.message)); }
    v.replaceChildren(fresh); $("#main").focus({ preventScroll: true });
  }
  function signOut() { key = ""; me = null; sessionStorage.clear(); demo = false; $("#nav").hidden = true; $("#signout").hidden = true; $("#who").textContent = ""; $("#view").replaceChildren(); $("#login").hidden = false; }
  async function boot() {
    try { me = await get("/api/v1/me"); } catch (e) { $("#login").hidden = false; $("#loginerr").textContent = e.message; return; }
    $("#login").hidden = true; $("#signout").hidden = false;
    const b = me.branding; if (b) { $("#brand").textContent = b.product_name; document.documentElement.style.setProperty("--accent", b.primary_color); }
    $("#who").textContent = (demo ? "DEMO · " : "") + me.email + " · " + me.role + (me.tenant ? " · " + me.tenant : "") + (me.impersonating ? " (viewing as agency)" : "");
    if (me.role === "agency_admin" && !viewAs) page = "agency"; else if (page === "agency" && me.role !== "agency_admin") page = "overview";
    drawNav(); render();
  }
  function applyLang() { document.documentElement.lang = lang; $("#lang").value = lang; document.querySelectorAll("[data-t]").forEach((e) => (e.textContent = t(e.dataset.t))); $("#signout").textContent = t("signout"); }
  $("#lang").addEventListener("change", (e) => { lang = e.target.value; localStorage.setItem("lang", lang); applyLang(); if (me) { drawNav(); render(); } });
  $("#signout").addEventListener("click", signOut);
  $("#login").addEventListener("submit", (e) => { e.preventDefault(); key = $("#key").value; sessionStorage.setItem("key", key); $("#loginerr").textContent = ""; boot(); });
  $("#demo").addEventListener("click", () => { demo = true; boot(); });
  applyLang();
  if (demo || key) boot(); else $("#login").hidden = false;
})();
