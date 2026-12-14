"""Regenerate notes/03-plan/BUILD_PLAN.md from FEATURES.md and the phase data below.

FEATURES.md is the source for each feature's name, status and tier (edit it by hand).
This file holds the phase order, exit gates, notes and the feature-to-phase assignment.
Run:  python3 notes/tools/plan.py   (writes BUILD_PLAN.md, prints warnings)
"""
import re
import sys
from pathlib import Path
D=str(Path(__file__).resolve().parents[1])+"/"
rows={}
for l in open(D+"02-product/FEATURES.md"):
    m=re.match(r'^\| (\d+\.\d+) \| (.+?) \| (✅|◐|❌)[^|]*\| (.*?) \| (\w)\*? \|',l)
    if m: rows[m.group(1)]=dict(name=m.group(2),st=m.group(3),tier=m.group(5))
def X(s):
    out=[]
    for t in s.split():
        if '-' in t:
            a,b=t.split('-'); p,i=a.split('.'); j=b.split('.')[-1]
            out+= [f"{p}.{k}" for k in range(int(i),int(j)+1)]
        else: out.append(t)
    return out
P=[
("0","Stabilise what exists and build the test harness",
 "Everything later depends on a call path that cannot double-transfer or hang, and on a way to prove a change did not break it.",
 "nothing",
 "No second transfer can start while one runs (unit test). Every LiveKit call has a timeout. A scripted-call eval runs against all four model providers and fails the build on regression. The agent starts with no fixed IP in config. Phone-number parsing is no longer NANP-only (see hardening items).",
 "1.9 1.10 1.11 1.12 9.9 3.13 7.6",
 ["Items not in the catalog: replace NANP-only normalization in `src/tools.py` and `backend/main.py` with an international parser (E.164 plus region); remove `account_status` hard-coding; move Frontier-specific wording out of code (it becomes the telecom profile in phase 1).",
  "Add structured transfer outcomes first, then the guard, so the guard returns a typed result the model can speak to."]),
("1","Business profile and call lifecycle",
 "This is the spine. Every industry is a profile on top of one runtime, so the profile must exist before any industry feature.",
 "phase 0",
 "A business is fully described by one profile (number, name, greeting, voice, hours, holidays, locations, services, transfer targets, languages, glossary). Dialing a different number loads a different profile with no code change. After-hours, disclosure and recording-consent lines play from the profile. The existing telecom flow runs as one profile with unchanged behavior.",
 "10.1 4.3 2.7 4.10 18.2 18.3 18.38 17.10 1.19 18.32 17.1 17.5 6.1 6.2 17.7 12.12 12.13 12.14 1.22 1.21 17.11 17.12 17.9 17.6 20.1 20.2 20.3 20.4 20.5 20.6 20.7 20.8 20.25 1.24 1.25",
 ["Profile is data (YAML or JSON, validated by a schema), loaded by dialed number, rendered into the prompt. Start with files; move to a database only in phase 10.",
  "Multi-tenant here means isolation of config and data by tenant id from day one, even though the admin console comes later. Retrofitting tenant ids is expensive.",
  "Hours, holidays and locations are evaluated by code, never by the model."]),
("2","Keypad, routing and handoff",
 "Routing and handoff are what the product does today. They need the profile (targets, hours) and must be solid before the assistant starts doing more on its own.",
 "phase 1",
 "A keypad press and a spoken request go through one router with the verification gate. Message taking saves before the confirmation is spoken. Transfers are cold or warm per profile; the human receives a reason and summary and the caller is not asked to repeat. Escalation rules fire on request, anger, or two confused exchanges. A transfer target is only dialed if it is in the profile allow-list.",
 "2.2 2.3 2.4 2.5 2.6 1.18 1.16 1.14 1.13 1.15 1.17 17.3 17.4 3.10 14.1 14.2 14.3 14.4 14.5 14.6 17.13 18.31 18.39 18.40 1.23 20.26",
 ["Build the router (2.3) before DTMF details; DTMF and speech both emit the same intents.",
  "Platform-outage fallback (17.4) needs a carrier-side forward rule; plan it with the carrier setup, not only in code."]),
("3","Conversation intelligence and knowledge",
 "Once routing is safe, make the assistant understand and answer. Answers must be grounded before any write action exists.",
 "phase 1 (profile and glossary), phase 2 (escalation)",
 "Intent with confidence and a 'not sure' path. Slot filling asks only for missing fields. Numbers, dates, addresses and emails are read back and corrected. A question outside the knowledge base ends in a handoff, not a guess. Injection and guardrail tests pass.",
 "12.1 12.2 12.3 12.4 12.5 12.6 12.7 12.8 12.9 12.10 12.11 4.4 4.5 4.6 4.7 4.8 18.44 11.14 15.1 15.2 15.3 15.4 18.30 18.29 18.4 20.9 20.10 20.11 20.12 20.13 20.14 20.15 20.16 20.17 20.18 20.19 20.20",
 ["Knowledge ingestion (18.44) is a pipeline with human review of the extracted FAQs before they go live.",
  "Caller memory (12.8, 18.29) stores the minimum and needs the retention rules from phase 9 before it is switched on for real callers."]),
("4","Action layer and integration framework",
 "Every write, payment or lookup goes through one layer with permission tiers, verification levels, confirmation, idempotency, timeouts and an audit trail. Build it before any specific action so no feature bypasses it.",
 "phase 3",
 "A tool declares its tier (read, write, money) and the verification it needs; the layer enforces both. Writes are confirmed aloud and are idempotent. Each action is audited. A connector interface exists with retries, timeouts and a circuit breaker; a fake connector passes the same tests as a real one. Step-up verification variants work.",
 "13.1 13.2 13.3 13.4 13.5 13.6 13.7 13.8 13.9 8.2 8.3 8.4 8.5 8.6 8.8 8.9 8.10 17.28 3.15 3.7 18.16 18.17 18.18 18.41 3.8 3.9 3.11 3.12 17.14 20.21",
 ["Define the connector interface first (list, get, create, update, cancel, with capability flags), then write connectors against it.",
  "Connector order after Google Calendar is set by the systems named in `INDUSTRY_CATALOG.md`; pick by what the first clients actually use."]),
("5","Booking and scheduling",
 "Booking is the most shared capability (20 of 26 industries) and the main reason buyers pay. It rides on the action layer.",
 "phase 4",
 "Google Calendar: availability, book, move, cancel, with read-back, per-provider and per-resource calendars, service durations and prerequisites. Bookings survive a retried tool call without duplicating. Waitlist backfill, recurring series and prep instructions work. SMS or email confirmation goes out after booking.",
 "17.2 4.9 8.7 18.1 18.5 18.6 18.46 18.34 11.6 18.26 18.28 18.24 18.15 11.4 11.5 18.47 16.3 16.4",
 ["Demo and early clients: service account or per-client OAuth with the least scope that works. Production client calendars may need Google's app verification, so check current requirements early.",
  "Payments (11.4, 18.15): prefer pay-by-link by SMS first; capturing card numbers by voice brings the largest compliance burden, so it comes last and needs recording pause (18.41, phase 4)."]),
("6","Self-service and industry packs",
 "With the layers in place, each industry is a pack: a profile, a capability set, connectors and an eval set. Build packs in the order of the reuse ranking, so early packs make later ones cheaper.",
 "phases 1 to 5",
 "For each pack: a profile template, its scripted-call eval set passing, its connectors working against a test account, and its compliance flags reviewed. The first pack to pass is the template for the rest.",
 "11.1 11.2 11.3 11.7 11.8 11.9 11.10 11.11 11.12 11.13 11.15 18.7 18.8 18.9 18.10 18.11 18.12 18.13 18.14 18.19 18.20 18.21 18.22 18.23 18.25 18.27 18.35 18.36 18.43 18.45 18.48 17.25 20.22 17.29",
 ["Pack order: dental, home services, insurance, telecom (existing flow), then real estate, legal, restaurants, auto, retail, the rest by ranking in `INDUSTRY_CATALOG.md`.",
  "Industries tagged H (hypothesis) need a discovery call with a real operator before their pack is built."]),
("7","Outbound and proactive",
 "Outbound carries the heaviest legal risk, so it comes after inbound is stable and consent capture exists.",
 "phases 4 and 5 (consent, booking); phase 9 review for the target markets",
 "A campaign runs with consent checks, calling-hour windows, do-not-call handling, concurrency limits and a circuit breaker. Voicemail detection leaves the configured message. Reminders and speed-to-lead book through the same booking layer.",
 "5.1 5.2 5.3 5.4 5.5 5.6 5.7 2.8 2.9 16.1 16.2 16.5 16.6 17.21 17.22 17.23 18.37 18.42 18.33",
 ["Do not start outbound for a market until its calling rules are reviewed by counsel (see the compliance flags in `PORTFOLIO_AND_AGENCY_PLAN.md`)."]),
("8","Quality, evals and observability",
 "Starts in phase 0 with the harness and grows with every phase. These are the features that make the system sellable: proof, alerts and cost visibility.",
 "phase 0 harness; grows with every phase",
 "Every intent and tool has regression cases on all providers. Red-team set exists. Latency has a budget with alerts. A buyer can run the acceptance pack. Managers see summaries, outcomes and cost per call.",
 "7.2 7.3 7.4 7.5 7.7 7.9 7.10 7.11 7.12 15.5 15.6 15.7 17.8 17.15 17.16 17.18 17.20 17.27 20.23 20.24",
 ["Add eval cases in the same change as the feature; a feature without a case is not done.",
  "State the scope of every latency number (what is included and excluded) so it holds up when a buyer re-measures."]),
("9","Compliance and security",
 "Retention, audit, regional rules and a security pack. Some items must precede real callers (retention before memory, review before outbound), so this phase's gates are checked at those points rather than only at the end.",
 "runs alongside phases 3 to 7",
 "Retention and deletion are enforced for recordings, transcripts and memory. Data access is logged. Each target market has a reviewed rule set. A security assessment pack and an EU hosting option exist.",
 "6.3 6.5 6.6 17.24 17.26",
 ["Legal review is outside this repo's work; the code deliverable is making each rule configurable per market and per tenant."]),
("10","Product layer",
 "Only needed once more than a few clients exist. Until then, profile files and a runbook are enough.",
 "phases 1 and 8",
 "A manager can change hours, instructions and routing without a developer, with versions and rollback. There is a test sandbox on a draft profile. Onboarding connects a number and goes live. Usage is metered. Customers can own their provider keys.",
 "10.2 10.3 10.4 10.5 10.6 17.19 17.17 3.14",
 ["Shadow mode and staged rollout (17.15) are listed in phase 8 but need this layer's draft/live split for non-developers."]),
("U0","UI track: portal foundation",
 "The UI is built in parallel. It starts against an agreed read API and fixture data, so it does not wait for the backend to finish.",
 "phase 0 (API contract); tenant ids from phase 1",
 "A signed-in user sees only their tenant. Roles limit what each can do. The agency console lists clients. The portal reads from a documented API, and a fixture server lets the UI run with no backend.",
 "19.1 19.2 19.3 19.4 19.35",
 ["Write the portal API contract first (calls, messages, bookings, profile, usage) and treat it as versioned. Both sides test against it.",
  "Every backend feature that has a setting either ships its portal control or is marked 'file-config only' in its row."]),
("U1","UI track: call visibility",
 "Buyers judge the assistant by what they can see after a call, and the team needs it to review test calls. This is the first screen to ship.",
 "phase 2 outcomes and transcript storage (7.2, 7.3)",
 "A manager can find any call, read the transcript, play the recording, see the summary, outcome and the actions taken, and flag it. Handed-off and failed calls are listed with reasons.",
 "19.5 19.6 19.8 19.9 19.10 19.13",
 ["Read-only first. The viewer needs stored transcripts, outcome codes and per-call action records, so those backend rows ship together with it."]),
("U2","UI track: inbox and alerts",
 "Taken messages and callback requests are only useful if someone sees and closes them.",
 "phase 2 message and callback features; SMS and email from phase 4",
 "Messages and callbacks appear with status and owner. Urgent items alert the right people on their chosen channel. Nothing is marked done without a person doing it.",
 "19.11 19.12",
 []),
("U3","UI track: self-serve configuration",
 "Lets managers change hours, wording, services, FAQs and routing without a developer, safely.",
 "phase 1 profile schema; phase 4 for integrations",
 "Every field of the profile that is meant for managers can be edited, previewed, published, diffed and rolled back. An invalid profile cannot be published. Calendar and CRM connections show their health.",
 "19.16 19.17 19.18 19.19 19.20 19.21 19.22 19.27 19.28",
 ["The profile schema drives the forms, so a new profile field does not need a hand-built screen.",
  "Publish validates the profile and runs the pack's eval set before it goes live."]),
("U4","UI track: bookings and analytics",
 "Shows the value delivered, which is what keeps a client.",
 "phase 5 booking; phase 8 metrics and cost",
 "Bookings made by the assistant can be viewed and corrected. The overview, value view and scheduled report match the stored call and cost data, with each figure's definition stated on the page.",
 "19.14 19.15 19.23 19.24 19.25 19.26 19.7",
 ["Value estimates need inputs from the client (average booking value, staff cost); show them as estimates and label the assumptions."]),
("U5","UI track: agency and business operations",
 "Running many clients: templates, cross-client health, data controls, billing and branding.",
 "phases 8, 9 and 10",
 "A new client is created by cloning a template. The agency sees every client's alerts and eval status. Retention, export and deletion are available to the client. Changes are in an audit log.",
 "19.29 19.30 19.31 19.32 19.33 19.34",
 []),
("11","Scale and reliability",
 "Capacity, failover and disaster recovery, sized by real traffic.",
 "phase 8 measurements",
 "Load test results are documented, autoscaling and health checks are in place, and runbooks exist for the failures seen in alerts.",
 "9.5 9.6 9.7 9.8 7.8 7.13",
 ["Second carrier and second region only if a client's requirements or the measured outage history justify them."]),
]

# Status line shown under a phase heading (hand-maintained; PROGRESS.md is the record).
STATUS={
 "0":"built and verified offline; the all-provider live eval run and a secrets manager remain. See `PROGRESS.md`.",
 "2":"first slice built and verified offline: one router for speech, keypad and escalation, keypad menu and number entry, message taking, handoff records and reasons, the transfer allow-list, escalation rules. Also built offline: multi-level menus, second-model fallback, overflow, priority callers, end-call tool, screen pop and transcript in the handoff record. Not built: warm transfer, transfer-then-resume, hand back, hold music, presence-aware routing, voicemail transcription, bystander filtering (all need a live call, a connector or recording). See `PROGRESS.md`.",
 "3":"built offline, not yet on live calls: FAQ answers and a scripted safety line, slot-by-slot intake with read-back, relative-date resolution, spoken numbers and dates, option presentation, repair ladder, tone hints, caller memory, output guardrails, prompt-injection defence, sensitive-topic disclaimers, Spanish and French phrase sets (first pass, needs a native speaker), knowledge ingestion with human review. Not built: intent confidence, speech-vocabulary boosting, hybrid pre-recorded lines. See `PROGRESS.md`.",
 "4":"built offline against fakes: action layer (tiers, verification, confirmation tokens, idempotency, breaker, audit, undo, daily limits, data minimization), connector interfaces with fakes, Google Calendar, webhook, Twilio, SMTP and Stripe adapters. No adapter has touched a real service.",
 "5":"built offline: availability from hours, holidays, buffers and resources; book, move, cancel, series, waitlist with backfill, classes. Needs a real calendar to verify.",
 "6":"built offline: lookups, scripts, step-up checks, payment and form links, summaries by text and email, account changes, consent log, ten industry packs and a client generator. Packs are fictional starter data. Taking a card number by phone is deliberately not built.",
 "7":"built offline: campaign scheduler (windows, retries, concurrency, breaker), do-not-call list, voicemail and screener handling, reminder, no-show and new-lead generators, IVR key presses with loop detection. No outbound call has been placed; dialling, answer detection and keypad presses need a live check. Legal review required first (see `COMPLIANCE.md`).",
 "8":"built offline: outcome codes, quality tags, call records, aggregates, alerts, provider comparison, review sampling, cost estimates (prices unverified), latency benchmark, load test of this repo's own code, red-team and language sets, prompt lint, acceptance pack, tracing. Live model-graded evals and measured latency are not done.",
 "9":"built offline: PII masking, SSRF guard, webhook signing, rate limits and spam filter, encrypted token vault, retention and erase, audit log, compliance, EU hosting and security documents. Not done: an independent penetration test, MFA, encryption at rest, a secrets manager, native-speaker review, legal review.",
 "10":"built offline: multi-tenant profiles, draft and publish with versions, roles, SSO (generated keys only), onboarding checklist, usage metering and computed invoices (no payment collection), template cloning.",
 "U0":"built and tested offline: sign-in (keys, SSO), roles, tenant isolation, responsive accessible page with English and Spanish. Checked in a simulated DOM, not in a real browser.",
 "U1":"built offline: call log, detail with timeline, search, flag with notes feeding eval cases, CSV export, missed and failed view. Not built: transcript and recording playback, listen-in and takeover.",
 "U2":"built offline: message inbox with status, assignee and text reply, alert preferences and delivery. Delivery needs a scheduler and real SMS or email connectors.",
 "U3":"built offline: editors for the customer-editable profile sections, draft and publish with diff, version history and rollback, prompt preview, knowledge review. Not built: audio preview.",
 "U4":"built offline: bookings view with edit and cancel, waitlist, overview, value, quality and weekly report, each with its definition.",
 "U5":"built offline: agency console, view-as with audit, templates, plan and branding per client, white-label by domain. No custom-domain hosting or billing provider.",
 "11":"built offline: health-check script, capacity calculator, runbooks. Carrier failover, a second region and backups are documented plans only, not built or drilled. Load test covers this repo's code only.",
 "1":"built and verified offline, except cached greeting audio, pre-recorded lines, speech-vocabulary boosting and filler beyond the caller-number lookup. Behaviour with real models is not measured. See `PROGRESS.md`.",
}
# (Phase 2 status is added below.)
# Pointers to better implementations (see 07-research/BETTER_IMPLEMENTATIONS.md), shown first in Build notes.
BI="**Better implementations (see `BETTER_IMPLEMENTATIONS.md`):** "
EXTRA={
 "1":BI+"done offline: `with_filler` for the caller-number lookup (17.9), the `NOISE_MODEL` setting (1.24), per-profile turn sensitivity (1.25) and the silence guard. Still to do live: A/B `bvc` against `bvc_telephony` on calls, check noise cancellation on a self-hosted server, choose sensitivity values, check backchannel and echo handling per provider (section 5).",
 "2":BI+"keypad entry (2.4) is our own small accumulator in code, not the framework's `GetDtmfTask` (that task needs the model and is beta; revisit after live tests); add `EndCallTool` so goodbye works in any language, keeping our code guard; save before the farewell (1.18).",
 "5":BI+"the MIT Hiberius repo has the Google Calendar rules (free/busy, lead time, step, buffer, max days) and encrypted token storage; use LiveKit's `Calendar` protocol and `FakeCalendar` for the interface. This replaces the AGPL AIReceptionist as the main reference.",
 "6":BI+"`ToolSearchToolset` only if a pack has about 15 or more tools; never as the only route to a gated tool.",
 "7":BI+"use the framework's answering-machine detection; Dograh's patterns become a test corpus.",
 "8":BI+"add the framework's judges and simulated callers as the live, model-graded layer; keep `evals/runner.py` as the offline layer.",
}
assigned={}
for n,*_ ,ids,_n in [(p[0],)+p[1:] for p in P]:
    pass
ph_ids={}
for p in P:
    ids=X(p[5]); ph_ids[p[0]]=ids
    for i in ids:
        if i in assigned: print("DUP",i,assigned[i],p[0])
        assigned[i]=p[0]
unk=[i for i in assigned if i not in rows]; print("unknown",unk,file=sys.stderr)
todo=[k for k,v in rows.items() if v['st']!='✅' and k not in assigned]; print("unassigned",todo,file=sys.stderr)
built=[k for k,v in rows.items() if v['st']=='✅' and k in assigned]; print("built-but-assigned",built,file=sys.stderr)

o=[]
o.append("---\ntags: [plan]\n---\n")
o.append("# Build plan: all features, ordered by dependency\n")
o.append(f"Written for the product owner and whoever builds this. It orders the work in `FEATURES.md` ({len(rows)} features) so that each phase stands on the one before it. The user interface is a **parallel track** (phases U0 to U5) built alongside the backend phases, not after them. There are **no dates**: a phase is finished when its exit gate is met, not when time passes. For each feature, `REUSE_MAP.md` says which open-source repo already has something to borrow, and which file. How real calls go, and whether the plan supports them, is in `CONVERSATION_SCENARIOS.md`. Industry detail is in `INDUSTRY_CATALOG.md`; the older `TODO.md` roadmap is superseded by this ordering for features.\n")
o.append("Everything here is a proposed design. Nothing has been built or load-tested, and effort sizes are deliberately left out.\n")
o.append("## 1. Principles\n")
for t in ["**Build once, configure per client.** A capability is code. An industry is a profile, a capability set, connectors and an eval set. Client-specific code is a last resort.",
 "**One path for every action.** Anything that writes, books, pays or discloses data goes through the action layer (phase 4). No feature calls an external system directly from the prompt or a tool.",
 "**Code decides, the model speaks.** Hours, verification, limits, permissions and transfer targets are enforced in code. The model only chooses wording and when to call a tool.",
 "**Done means proven.** A feature is done when it has eval cases that pass on every supported provider, is configurable per profile, logs an outcome, and has a documented failure behavior (what the caller hears when it breaks).",
 "**Fail toward a human.** Any unrecoverable error ends in a handoff or a saved message, never silence.",
 "**Licensing.** Reuse code only from MIT, BSD and Apache repos. AIReceptionist is AGPL-3.0: take ideas, never code.",
 "**UI in parallel.** Every backend capability that has a manager-facing setting ships with its portal control, or is marked file-config only. The UI works against a versioned API and fixture data so neither side blocks the other.",
 "**Status ✅ features stay.** The 25 built features are kept under regression tests and are not re-planned here."]:
    o.append("- "+t)
o.append("\n## 2. Target architecture\n")
o.append("""```mermaid
flowchart TB
  C[Carrier: Twilio / Telnyx] --> L[LiveKit SIP + agent worker]
  L --> R[Call runtime: session, CallController, router]
  R --> PR[Profile loader by dialed number]
  PR --> CE[Conversation engine: intents, slots, knowledge, guardrails]
  CE --> AL[Action layer: tiers, verification, confirm, idempotency, audit]
  AL --> CN[Connectors: calendar, CRM, ticketing, SMS, payments]
  R --> H[Handoff: transfer, message, callback]
  R --> O[Observability: transcripts, outcomes, cost, alerts]
  CE --> O
  AL --> O
  PR --> ADM[Admin and sandbox]
  O --> EV[Eval harness]
```
""")
o.append("## 3. Phase dependencies\n")
o.append("""```mermaid
flowchart LR
  P0[0 Stabilise + harness] --> P1[1 Profile + lifecycle]
  P1 --> P2[2 Keypad, routing, handoff]
  P1 --> P3[3 Conversation + knowledge]
  P2 --> P3
  P3 --> P4[4 Action layer + framework]
  P4 --> P5[5 Booking]
  P5 --> P6[6 Industry packs]
  P4 --> P6
  P5 --> P7[7 Outbound]
  P0 -.-> P8[8 Quality + observability]
  P8 -.-> P6
  P3 -.-> P9[9 Compliance + security]
  P9 -.-> P7
  P1 --> P10[10 Product layer]
  P8 --> P10
  P8 --> P11[11 Scale + reliability]
  P0 -.-> U0[U0 Portal foundation]
  U0 --> U1[U1 Call visibility]
  U1 --> U2[U2 Inbox + alerts]
  U0 --> U3[U3 Self-serve config]
  U3 --> U4[U4 Bookings + analytics]
  U4 --> U5[U5 Agency + business ops]
  P2 -.-> U1
  P1 -.-> U3
  P5 -.-> U4
```
Solid arrows are hard dependencies. Dotted arrows mean the later phase can start but its exit gate needs the earlier one.
""")
o.append("## 4. Phase summary\n")
o.append("| Phase | Name | Features | M | S | C |\n|---|---|---|---|---|---|")
tot=0
for p in P:
    ids=[i for i in ph_ids[p[0]] if rows[i]['st']!='✅']; t=[rows[i]['tier'] for i in ids]; tot+=len(ids)
    o.append(f"| {p[0]} | {p[1]} | {len(ids)} | {t.count('M')} | {t.count('S')} | {t.count('C')} |")
o.append(f"| | **Total to build** | **{tot}** | | | |\n")
o.append("Already built (✅): "+str(sum(1 for v in rows.values() if v['st']=='✅'))+". Partial items (◐) are included in their phase.\n")
o.append("## 5. Phases\n")
for p in P:
    n,name,why,dep,gate,_,notes=p
    o.append(f"### Phase {n}: {name}\n")
    o.append(f"**Why here:** {why}\n")
    o.append(f"**Depends on:** {dep}\n")
    if n in STATUS: o.append(f"**Status (2026-12-14):** {STATUS[n]}\n")
    o.append(f"**Exit gate:** {gate}\n")
    notes=([EXTRA[n]] if n in EXTRA else [])+list(notes)
    if notes:
        o.append("**Build notes:**")
        for t in notes: o.append("- "+t)
        o.append("")
    o.append("| # | Feature | Now | Tier |\n|---|---|---|---|")
    for i in ph_ids[n]:
        r=rows[i]; o.append(f"| {i} | {r['name']} | {r['st']} | {r['tier']} |")
    o.append("")
o.append("## 6. How an industry pack is assembled\n")
o.append("""1. Discovery with a real operator (required for industries tagged H).
2. Copy the closest existing profile template; set services, hours, locations, glossary, escalation rules and transfer targets.
3. Switch on the capabilities listed for the industry in `INDUSTRY_CATALOG.md`; anything not built yet becomes a ticket against the phase it belongs to.
4. Connect the client's systems through existing connectors; build a new connector only against the connector interface.
5. Write the pack's eval set (about 30 scripted calls covering the common call types, edge cases and an escalation case) and pass it on all providers.
6. Review the industry's compliance flags with counsel for each market served.
7. Run in shadow mode or on a small share of calls, then widen.
""")
o.append("## 7. Cross-cutting rules for every phase\n")
for t in ["Each feature is switchable per profile (default off for anything that writes or bills).",
 "Each tool has a timeout, a retry rule, and spoken failure wording.",
 "No phone numbers, card numbers or health details in logs; masking tests exist before the first real call (see 3.8).",
 "Every change adds or updates eval cases; the harness runs before merge.",
 "Wording changes are tested on the transcript set, since wording drives whether callers ask for a human.",
 "Provider-specific behavior stays behind the session builder, so a model change does not touch features."]:
    o.append("- "+t)
o.append("\n## 8. Decisions needed before the matching phase starts\n")
o.append("""| Before phase | Decision |
|---|---|
| 1 | Profile format (YAML vs JSON) and where profiles live (repo, object store, database) |
| 1 | Which languages are required first (affects glossary, TTS voices, evals) |
| 4 | Whether one action layer serves both voice and later text channels |
| 5 | Calendar auth approach per delivery model (hosted vs client-owned accounts) |
| 5 | Payments: pay-by-link only, or card capture by voice |
| 6 | First pack order, confirmed against real leads |
| 7 | Whether outbound is offered at all in the first markets |
| 9 | Which markets launch first, which sets the compliance rules to implement |
| U0 | Web stack and sign-in provider (own auth or a hosted one); one portal for clients and agency, or two |\n| U3 | Which profile fields managers may edit versus agency-only |\n| 10 | Hosted-only vs handover: handover needs per-client deployment tooling |
""")
o.append("\n## Related")
o.append("[FEATURES](../02-product/FEATURES.md) · [PROGRESS](PROGRESS.md) · [ARCHITECTURE](../04-design/ARCHITECTURE.md) · [REUSE_MAP](../07-research/REUSE_MAP.md) · [CONVERSATION_SCENARIOS](../06-testing/CONVERSATION_SCENARIOS.md) · [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md) · [INDUSTRY_CATALOG](../02-product/INDUSTRY_CATALOG.md) · [PLAN_INDEX](PLAN_INDEX.md)")
out=D+"03-plan/BUILD_PLAN.md" if "--write" in sys.argv else "/dev/stdout"
if "--write" not in sys.argv: print("dry run; pass --write to overwrite BUILD_PLAN.md", file=sys.stderr)
open(out,"w").write("\n".join(o)+"\n")
print("total",tot,"nonbuilt",sum(1 for v in rows.values() if v['st']!='✅'),file=sys.stderr)
