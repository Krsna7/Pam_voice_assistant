"""ONE-TIME SCRIPT, kept as history. Do not rerun: it appends to or rewrites pages that have since been edited by hand,
and it points at paths from a scratch folder. See notes/tools/README.md.
To run anyway: python3 this_file.py --force (and expect duplicates)."""
import sys
if "--force" not in sys.argv:
    raise SystemExit("archived one-time script; see notes/tools/README.md")
import re
D="/Users/krishnan/Downloads/voice-agent/notes/"
R=[
("19.1","Portal shell: sign-in, tenant isolation, responsive web app","M"),
("19.2","Roles: owner, manager, staff, read-only; agency admin across tenants","M"),
("19.3","Agency console: all clients with health, usage, alerts and recent failures","M"),
("19.4","Agency staff can open a client's portal view, with every access audited","S"),
("19.5","Call log: filter by date, outcome, location, caller and handoff status","M"),
("19.6","Call detail: transcript, recording player, summary, outcome, actions taken, timeline","M"),
("19.7","Live calls view, with optional listen-in and takeover","C"),
("19.8","Search across transcripts and summaries","S"),
("19.9","Flag a call as wrong or good, with a note that feeds eval cases","S"),
("19.10","Export calls, messages and bookings (CSV)","S"),
("19.11","Message and callback inbox: status, assignee, mark done, reply by SMS or email","M"),
("19.12","Alerts for urgent calls and messages by email, SMS or push, with per-user preferences","M"),
("19.13","Missed, failed and handed-off calls view with reasons","M"),
("19.14","Bookings made by the assistant: view, edit, cancel, reschedule","S"),
("19.15","Waitlist view and manual backfill","C"),
("19.16","Hours, holidays and closure banners editor","M"),
("19.17","Greeting, voice, persona and wording editor with audio preview","S"),
("19.18","Services, prices, durations and prerequisites editor","M"),
("19.19","Knowledge base and FAQ editor, with review of auto-ingested content before it goes live","M"),
("19.20","Routing, escalation rules and transfer-target editor","M"),
("19.21","Locations management with per-location settings","S"),
("19.22","Draft and publish with change diff, version history and rollback","M"),
("19.23","Overview dashboard: calls answered, after-hours calls, bookings, handoffs, minutes","M"),
("19.24","Value view: estimated revenue captured and cost per call or per booking","S"),
("19.25","Scheduled email report (weekly or monthly) and trends","S"),
("19.26","Quality view: tags, sentiment, review queue and sampled calls","S"),
("19.27","Integrations page: connect Google Calendar, CRM and ticketing, with connection health","M"),
("19.28","Phone numbers and routing setup status, with test-call button","S"),
("19.29","Billing: plan, usage, invoices","C"),
("19.30","Data controls: retention settings, export, delete a caller's data","M"),
("19.31","Audit log viewer: who changed what and when","S"),
("19.32","Template library: clone a profile for a new client","M"),
("19.33","Cross-client eval and alert overview for the agency","S"),
("19.34","White-label branding and custom domain","C"),
("19.35","Accessible, mobile-friendly UI; translated UI for non-English markets","S"),
]
p=D+"02-product/FEATURES.md"; s=open(p).read()
if "## 19." in s: s=s[:s.index("## 19.")]+s[s.index("## Counts"):]
t=["## 19. Business portal and agency console (built in parallel with the backend)\n",
"The screens a business owner, their staff and your agency use. They are the user-facing side of the capabilities above: 7.9 (dashboard), 7.2 and 7.5 (transcripts, summaries), 10.2 (admin and versions), 10.3 (sandbox), 10.4 to 10.6 (roles, onboarding, metering), 17.19 and 17.20 (manager control and summaries). Those rows stay as the backend capability; rows here are the screens over them. The UI is built alongside the backend in its own track (see `BUILD_PLAN.md`, UI track), starting with a read-only call and message viewer.\n",
"| # | Feature | Status | Source | Tier |","|---|---|---|---|---|"]
for i,n,tr in R: t.append(f"| {i} | {n} | ❌ | own | {tr} |")
t.append("")
i=s.index("## Counts"); s=s[:i]+"\n".join(t)+"\n"+s[i:]
s=s.replace("Sections 11 to 16 describe","Section 19 adds the business portal and agency console, built in parallel. Sections 11 to 16 describe",1) if "Section 19 adds" not in s else s
rows=[l for l in s.splitlines() if re.match(r'^\| \d+\.\d+ ',l)]
ok=sum('| ✅' in l for l in rows); pa=sum('| ◐' in l for l in rows); tot=len(rows)
s=re.sub(r"\| ✅ built \| \d+ \|\n\| ◐ partial \| \d+ \|\n\| ❌ not started \| \d+ \|\n\| \*\*Total\*\* \| \*\*\d+\*\* \|",
 f"| ✅ built | {ok} |\n| ◐ partial | {pa} |\n| ❌ not started | {tot-ok-pa} |\n| **Total** | **{tot}** |",s)
open(p,"w").write(s); print(tot,ok,pa,tot-ok-pa)

# --- build plan: add UI track phases ---
q="/private/tmp/claude-501/s/823060524004/scratchpad/plan.py"; c=open(q).read()
ui='''("U0","UI track: portal foundation",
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
'''
if '"U0"' not in c:
    c=c.replace('("11","Scale and reliability"',ui+'("11","Scale and reliability"',1)
c=c.replace('(239 features)','({TOTAL} features)')
c=c.replace('o.append("Written for the product owner and whoever builds this. It orders the work in `FEATURES.md` ({TOTAL} features)','o.append(f"Written for the product owner and whoever builds this. It orders the work in `FEATURES.md` ({len(rows)} features)')
c=c.replace("so that each phase stands on the one before it.","so that each phase stands on the one before it. The user interface is a **parallel track** (phases U0 to U5) built alongside the backend phases, not after them.")
c=c.replace("  P8 --> P11[11 Scale + reliability]\n```","  P8 --> P11[11 Scale + reliability]\n  P0 -.-> U0[U0 Portal foundation]\n  U0 --> U1[U1 Call visibility]\n  U1 --> U2[U2 Inbox + alerts]\n  U0 --> U3[U3 Self-serve config]\n  U3 --> U4[U4 Bookings + analytics]\n  U4 --> U5[U5 Agency + business ops]\n  P2 -.-> U1\n  P1 -.-> U3\n  P5 -.-> U4\n```")
c=c.replace('| 10 | Hosted-only vs handover','| U0 | Web stack and sign-in provider (own auth or a hosted one); one portal for clients and agency, or two |\\n| U3 | Which profile fields managers may edit versus agency-only |\\n| 10 | Hosted-only vs handover')
c=c.replace("**Status ✅ features stay.**","**UI in parallel.** Every backend capability that has a manager-facing setting ships with its portal control, or is marked file-config only. The UI works against a versioned API and fixture data so neither side blocks the other.\",\n \"**Status ✅ features stay.**")
open(q,"w").write(c)
