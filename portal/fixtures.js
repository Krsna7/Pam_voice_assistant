// Fixture server: the portal runs on this when you open it with ?demo (or press "Try the demo") and no backend is needed.
// Everything here is fictional.
(function () {
  const day = (n) => new Date(Date.now() - n * 864e5).toISOString();
  const DEF = {
    calls: "Calls answered by the assistant, from the call record saved when the call ended.",
    containment: "Calls where the caller's request was finished without a person (a booking, a form, a message, an answer), divided by all calls. A call is not contained if it ended in a transfer.",
    transfer_rate: "Calls that ended in a transfer that the carrier accepted, divided by all calls.",
    avg_latency_s: "Average end-to-end reply time the model reported, over calls that measured it.",
    cost_per_call: "Estimated model cost from reported token usage. An estimate: telephony and platform fees are not included.",
    after_hours: "Calls that started when the business's hours said it was closed.",
  };
  const calls = [
    { room: "demo-1", ts: day(0), outcome: "booked", duration_s: 142, summary: "Booked a cleaning for Thursday.", tags: [], provider: "gemini", flag: "" },
    { room: "demo-2", ts: day(1), outcome: "transferred", duration_s: 96, summary: "Caller asked for a person about a billing question.", tags: ["frustrated_caller"], provider: "gemini", flag: "" },
    { room: "demo-3", ts: day(1), outcome: "message_taken", duration_s: 71, summary: "After hours: message taken for the front desk.", tags: [], provider: "openai", flag: "" },
    { room: "demo-4", ts: day(2), outcome: "answered", duration_s: 38, summary: "Answered a parking question from the FAQ.", tags: ["knowledge_gap"], provider: "openai", flag: "good" },
  ];
  const state = {
    messages: [
      { id: "m1", ts: day(0), name: "Pat", callback_number: "•••• 0123", message: "Please call me back about my invoice.", status: "new", assignee: "" },
      { id: "m2", ts: day(2), name: "Sam", callback_number: "•••• 0456", message: "Can I move my appointment to next week?", status: "in_progress", assignee: "Dana" },
    ],
    bookings: [
      { id: "b1", start: new Date(Date.now() + 864e5).toISOString(), service: "cleaning", resource: "dr_lee", name: "Alex", status: "booked", source: "voice" },
      { id: "b2", start: new Date(Date.now() + 2 * 864e5).toISOString(), service: "exam", resource: "dr_kim", name: "Robin", status: "booked", source: "voice" },
    ],
    draft: { greeting: { verified: "Thanks for calling Demo Dental, how can I help?" }, faqs: [{ id: "parking", question: "Where do I park?", answer: "Free parking is behind the building." }] },
    live: { greeting: { verified: "Thanks for calling Demo Dental." }, faqs: [{ id: "parking", question: "Where do I park?", answer: "Free parking is behind the building." }] },
    versions: [{ version: 1, by: "owner@demo.example", at: day(5), note: "new greeting", changes: 1 }, { version: 0, by: "system", at: day(30), note: "before the portal", changes: 0 }],
  };
  const clients = [
    { tenant: "demo_dental", name: "Demo Dental", calls: 4, minutes: 5.8, alerts: [], failures: 0, plan: "starter", eval: { passed: 40, total: 40 }, health: "ok" },
    { tenant: "demo_law", name: "Demo Law", calls: 12, minutes: 31.2, alerts: ["latency"], failures: 1, plan: "growth", eval: { passed: 39, total: 40 }, health: "attention" },
  ];
  const E = (code, text) => { const e = new Error(text); e.status = code; return e; };

  function handle(method, path, body) {
    const [p, qs] = path.split("?");
    const q = new URLSearchParams(qs || "");
    if (p === "/api/v1/me") return { email: "owner@demo.example", role: "owner", tenant: "demo_dental", impersonating: false,
      permissions: ["calls.read", "analytics.read", "messages.read", "messages.write", "bookings.read", "bookings.write", "numbers.see", "calls.flag", "calls.export", "config.edit", "config.read", "config.publish", "integrations.read", "audit.read", "billing.read", "data.export", "data.erase", "retention.edit", "knowledge.edit", "users.manage", "agency.read"], branding: null };
    if (p === "/api/v1/overview") return { calls: 4, minutes: 5.8, containment: 0.75, transfer_rate: 0.25, avg_latency_s: 1.4, cost_per_call: 0.31, after_hours: 1, bookings: 1, handoffs: 1, period_days: 7,
      daily: [0, 1, 2, 3, 4, 5, 6].map((i) => ({ date: day(6 - i).slice(0, 10), calls: [1, 0, 2, 1, 0, 0, 0][i] + (i === 6 ? 1 : 0), minutes: 1 })), tags: { frustrated_caller: 1, knowledge_gap: 1 }, definitions: DEF };
    if (p === "/api/v1/calls") { const s = (q.get("q") || "").toLowerCase(); return calls.filter((c) => (!q.get("outcome") || c.outcome === q.get("outcome")) && (!s || c.summary.toLowerCase().includes(s))); }
    if (p === "/api/v1/calls/missed") return [{ room: "demo-2", ts: day(1), outcome: "transferred", reason: "transfer failed", summary: calls[1].summary }];
    let m = p.match(/^\/api\/v1\/calls\/([^/]+)(\/flag)?$/);
    if (m) { const c = calls.find((x) => x.room === m[1]); if (!c) throw E(404, "no such call");
      if (m[2]) { c.flag = body.verdict; return { ok: true }; }
      return { ...c, flag: { verdict: c.flag }, timeline: [{ step: "answered", detail: "demo_dental" }, { step: "outcome", detail: c.outcome }], transcript: null, transcript_note: "Transcripts are not stored unless the business sets retention.transcripts_days." }; }
    if (p === "/api/v1/messages") return state.messages.filter((x) => !q.get("status") || x.status === q.get("status"));
    m = p.match(/^\/api\/v1\/messages\/([^/]+)(\/reply)?$/);
    if (m) { const x = state.messages.find((y) => y.id === m[1]); if (!x) throw E(404, "no such message"); if (m[2]) { x.status = "in_progress"; return { sent: true }; } Object.assign(x, body); return x; }
    if (p === "/api/v1/bookings") return method === "GET" ? state.bookings : [];
    m = p.match(/^\/api\/v1\/bookings\/([^/]+)$/);
    if (m) { if (method === "DELETE") { state.bookings = state.bookings.filter((b) => b.id !== m[1]); return { cancelled: m[1] }; } const b = state.bookings.find((x) => x.id === m[1]); b.start = body.start; return { moved: m[1] }; }
    if (p === "/api/v1/waitlist") return [{ id: "w1", name: "Kim", service: "cleaning", when: "any morning", phone: "•••• 0789", status: "waiting" }];
    if (p === "/api/v1/config") return { draft: state.draft, editable: ["greeting", "faqs", "hours", "services"] };
    m = p.match(/^\/api\/v1\/config\/([a-z_]+)$/);
    if (m && method === "PUT") { state.draft[m[1]] = body.value; return { ok: true }; }
    if (p === "/api/v1/config/draft") { state.draft = JSON.parse(JSON.stringify(state.live)); return { ok: true }; }
    if (p === "/api/v1/config-diff") return JSON.stringify(state.draft) === JSON.stringify(state.live) ? [] : [{ path: "greeting.verified", was: state.live.greeting.verified, now: state.draft.greeting.verified }];
    if (p === "/api/v1/config-publish") { state.live = JSON.parse(JSON.stringify(state.draft)); state.versions.unshift({ version: state.versions.length, by: "owner@demo.example", at: new Date().toISOString(), note: body.note, changes: 1 }); return { version: state.versions[0].version }; }
    if (p === "/api/v1/config-versions") return state.versions;
    if (p.startsWith("/api/v1/config-rollback/")) return { restored: 0 };
    if (p === "/api/v1/config-preview") return { instructions: "You are the receptionist for Demo Dental...", tools: ["transfer_call", "take_message", "answer_question"], opening: "This is an automated assistant. Thanks for calling Demo Dental.", lint: [] };
    if (p === "/api/v1/value") return method === "GET" ? { period_days: 30, bookings: 12, leads: 3, messages: 20, estimated_value: 1160, model_cost: 8.4, cost_per_booking: 0.7, cost_per_call: 0.31, definition: "Estimated value = bookings, forms and messages the assistant completed, each times the value the business entered in settings. It is an estimate, not revenue, and does not include telephony or platform fees." } : body;
    if (p === "/api/v1/quality") return { tags: { frustrated_caller: 1, knowledge_gap: 1 }, review_queue: calls.filter((c) => c.tags.length), frustrated: 1, flagged: 1, definition: "Tags come from the call itself. The review queue holds every tagged call plus a 5% sample." };
    if (p === "/api/v1/integrations") return [{ kind: "calendar", provider: "fake", status: "sandbox", missing: [], note: "Test data only: nothing real is read or written." }, { kind: "sms", provider: "twilio", status: "missing_settings", missing: ["TWILIO_TOKEN"], note: "" }];
    if (p === "/api/v1/numbers") return { numbers: [{ number: "+1 555 555 0101", routes_here: true }], teams: [{ team: "front_desk", label: "Front desk", number_set: true, open_now: true }], test_call: "Call the number from a phone, or open the browser test page." };
    if (p === "/api/v1/onboarding") return { steps: [{ id: "number", text: "A phone number is assigned", done: true }, { id: "faq", text: "At least three FAQ answers", done: false }, { id: "test", text: "A test call was made", done: false }], ready: false, done: 1, total: 3 };
    if (p === "/api/v1/data/retention") return method === "GET" ? { calls_days: 365, messages_days: 90, handoffs_days: 90, intakes_days: 365, transcripts_days: 0 } : { ...body };
    if (p === "/api/v1/data/export-caller") return { messages: [], memory: { name: "demo" } };
    if (p === "/api/v1/data/erase-caller") return { memory: 1 };
    if (p.startsWith("/api/v1/export/")) return "time,outcome,summary\n" + calls.map((c) => [c.ts, c.outcome, c.summary].join(",")).join("\n");
    if (p === "/api/v1/audit") return [{ ts: day(0), actor: "owner@demo.example", resource: "config.publish", detail: "v2: 1 change(s)" }, { ts: day(3), actor: "agency@demo.example (agency)", resource: "view_as", detail: "agency admin opened demo_dental" }];
    if (p === "/api/v1/billing/usage") return { month: new Date().toISOString().slice(0, 7), calls: 4, minutes: 5.8, model_cost_estimate: 1.2, definition: "Minutes are the call durations the assistant recorded, rounded to 0.1." };
    if (p === "/api/v1/billing/invoice") return { month: new Date().toISOString().slice(0, 7), lines: [{ item: "starter plan", amount: 99 }], total: 99, note: "Computed from usage. No payment is collected here." };
    if (p === "/api/v1/alerts") return [{ id: "new_messages", level: "low", text: "1 message(s) waiting." }];
    if (p === "/api/v1/agency/clients") return clients;
    if (p === "/api/v1/knowledge/candidates") return [{ id: "walk_ins", question: "Do you take walk-ins?", answer: "Yes, on weekday mornings.", status: "pending", source: "https://example.com/faq" }];
    if (p === "/api/v1/knowledge/ingest") return { added: 1 };
    if (p.startsWith("/api/v1/knowledge/candidates/")) return { approved: body.decision === "approve" };
    throw E(404, "the demo has no data for " + p);
  }
  window.FIXTURES = { handle };
})();
