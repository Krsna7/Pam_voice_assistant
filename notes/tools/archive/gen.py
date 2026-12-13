"""ONE-TIME SCRIPT, kept as history. Do not rerun: it appends to or rewrites pages that have since been edited by hand,
and it points at paths from a scratch folder. See notes/tools/README.md.
To run anyway: python3 this_file.py --force (and expect duplicates)."""
import sys
if "--force" not in sys.argv:
    raise SystemExit("archived one-time script; see notes/tools/README.md")
import re, collections, sys
DOCS = "/Users/krishnan/Downloads/voice-agent/notes/"

# ---------- existing catalog IDs reused as capabilities ----------
BASE = {
 "1.8":"Cold transfer to a person/department", "1.14":"Warm transfer with spoken summary",
 "1.16":"Callback request", "1.18":"Message taking (saved before confirming)",
 "1.19":"Business hours and after-hours routing", "2.2":"DTMF input",
 "3.7":"Step-up verification for sensitive actions", "3.8":"PII masking in logs and model input",
 "4.4":"FAQ / knowledge-base answers", "4.6":"Structured data capture", "6.1":"Recording consent line",
 "11.1":"Outage / service-status check", "11.2":"Guided troubleshooting", "11.3":"Billing questions",
 "11.4":"Take a payment by phone", "11.7":"Order / ticket / case status", "11.8":"Open a ticket or case",
 "11.9":"Plan and package information", "12.4":"Capture and read back numbers, dates, addresses",
 "12.14":"Multiple languages", "14.1":"Reason + summary passed to the human",
 "17.1":"After-hours mode (answer, book or take a message)", "17.2":"Booking with writeback (availability, book, move, cancel)",
 "17.5":"AI disclosure at call start", "17.13":"Escalate on request, anger, or two confused exchanges",
 "17.21":"Speed-to-lead outbound", "17.22":"Reminders, no-show follow-up, reactivation (outbound)",
 "5.2":"Voicemail / screener detection (outbound)",
}
# ---------- new cross-industry capabilities (section 18) ----------
NEW = [
 ("18.1","Book with a specific provider, technician, room or resource"),
 ("18.2","Multi-location: per-location hours, numbers and routing"),
 ("18.3","Service catalog: durations, prices, prerequisites, who can perform"),
 ("18.4","New vs existing customer branching"),
 ("18.5","Waitlist and cancellation backfill"),
 ("18.6","Recurring appointments and series"),
 ("18.7","Emergency and urgent triage with immediate escalation"),
 ("18.8","Emergency-services redirect script, region-aware"),
 ("18.9","Structured intake with validation and conditional questions"),
 ("18.10","Lead qualification and scoring, routed to the right person"),
 ("18.11","Quote or estimate request with callback scheduling"),
 ("18.12","Dispatch: on-call paging and job creation in field-service software"),
 ("18.13","Order status lookup (read-only, verified)"),
 ("18.14","Returns, refunds and exchanges initiation"),
 ("18.15","Secure payment: masked capture or pay-by-link notification"),
 ("18.16","Verification variants: date of birth, last 4, PIN, one-time code"),
 ("18.17","Consent capture logged with timestamp (treatment, marketing, recording)"),
 ("18.18","Caller acting on behalf of someone else (authorized-person rules)"),
 ("18.19","Refill and renewal requests captured without advice"),
 ("18.20","Insurance and plan-acceptance questions, with coverage details captured"),
 ("18.21","Claim or incident first-notice intake"),
 ("18.22","Policy and account service requests (certificates, address changes)"),
 ("18.23","Matter intake with conflict-check data"),
 ("18.24","Reservation with party size, special requests and dietary notes"),
 ("18.25","Takeout or delivery order with menu modifiers"),
 ("18.26","Property inquiry and showing scheduling"),
 ("18.27","Maintenance request intake with priority rules"),
 ("18.28","Vehicle service scheduling with plate or VIN lookup"),
 ("18.29","Caller history recognition (welcome back, last visit)"),
 ("18.30","Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers"),
 ("18.31","VIP and priority-caller routing"),
 ("18.32","Closure, holiday and emergency-banner announcements"),
 ("18.33","Post-call survey by voice"),
 ("18.34","Class, event and tour registration"),
 ("18.35","Membership and subscription changes"),
 ("18.36","Outage and incident announcements"),
 ("18.37","Arrival-window notifications (outbound)"),
 ("18.38","Pronunciation and glossary dictionary per business"),
 ("18.39","Presence-aware transfer (only to staff who are available)"),
 ("18.40","Voicemail transcription and routing"),
 ("18.41","Recording pause during sensitive capture"),
 ("18.42","Opt-out and do-not-call capture"),
 ("18.43","Branching troubleshooting scripts for any product"),
 ("18.44","Per-business knowledge ingestion (documents, website) into FAQs"),
 ("18.45","Consent-based offer and upsell flows"),
 ("18.46","Appointment-prep instructions read out after booking"),
 ("18.47","Send a form or link after the call (notification only)"),
 ("18.48","After-hours on-call escalation for true emergencies only"),
]
CAP = dict(BASE); CAP.update(dict(NEW))
COMMON = ["17.5","6.1","1.18","14.1","17.13","1.19","4.4","12.4","1.8","18.38","18.44"]  # every business gets these

# ---------- industries: (name, evidence, calls, extra caps, systems, rules) ----------
I = [
("Dental practices","E","new-patient and existing bookings, reschedule or cancel, toothache emergencies, insurance questions, balance, recall reminders",
 ["17.2","18.1","18.3","18.4","18.5","18.7","18.8","18.20","18.46","18.16","18.17","18.30","17.22","18.2","3.8","18.29","3.7"],
 "Google Calendar first; Dentrix, Eaglesoft, Open Dental later","HIPAA if health data is stored; no clinical advice; emergency redirect"),
("Medical clinics and specialists","E","appointments, refill requests, test-result questions, referrals, billing, urgent symptoms",
 ["17.2","18.1","18.3","18.4","18.5","18.7","18.8","18.19","18.16","18.18","18.17","18.30","18.20","17.22","18.2","3.8","18.29","12.14","3.7"],
 "Google Calendar; EHR scheduling APIs later","HIPAA; never give medical advice; urgent symptoms go to a human or emergency services"),
("Aesthetic, med-spa and wellness","E","consultations, treatment bookings, pricing and packages, aftercare questions, memberships",
 ["17.2","18.1","18.3","18.4","18.5","18.35","18.46","18.17","18.30","17.22","18.2","18.29","18.10","18.45"],
 "Google Calendar; booking suites later","Health-data privacy; no medical claims"),
("Mental health and therapy","H","intake requests, scheduling, insurance, crisis situations, cancellations",
 ["17.2","18.1","18.4","18.9","18.7","18.8","18.20","18.16","18.17","18.30","18.6","17.22","3.8","18.41"],
 "Google Calendar; practice-management tools later","Strict privacy; crisis lines and human escalation; never advise"),
("Veterinary clinics","H","appointments, vaccine and refill requests, urgent pet emergencies, boarding, billing",
 ["17.2","18.1","18.3","18.4","18.5","18.7","18.8","18.19","18.29","17.22","18.2","18.46","18.48"],
 "Google Calendar; practice software later","Emergency after-hours handoff; no veterinary advice"),
("Pharmacies","H","refill status, hours, stock questions, transfer requests, delivery",
 ["18.19","18.16","18.18","18.17","18.30","18.13","18.2","3.8","18.32","1.16"],
 "Pharmacy systems later","Health-data privacy; no dosage advice"),
("Home services: HVAC, plumbing, electrical","E","emergency calls, quote requests, scheduling, technician ETA, billing",
 ["17.2","18.1","18.3","18.4","18.7","18.8","18.11","18.12","18.37","18.48","18.10","18.27","17.22","18.45","18.29","11.3","18.31","1.16"],
 "Google Calendar; ServiceTitan, Housecall Pro, Jobber later","Emergency triage (gas, flooding, no heat); after-hours on-call paging"),
("Cleaning, landscaping, pest control and waste","E","quotes, recurring service, reschedule, missed pickup, billing",
 ["17.2","18.1","18.3","18.6","18.11","18.12","18.37","18.10","18.35","11.3","11.7","18.27","18.36","18.2"],
 "Google Calendar; field-service tools later","Service-area checks; recurring schedules"),
("Real estate sales and agencies","E","property enquiries, viewings, valuations, buyer or seller lead capture, agent routing",
 ["17.2","18.1","18.26","18.10","17.21","18.9","18.31","18.39","18.4","17.22","18.2","18.29","18.45"],
 "Google Calendar; CRM and listing systems later","Fair-housing wording; no pricing promises"),
("Property management and leasing","H","maintenance requests, rent questions, leasing tours, emergencies, lockouts",
 ["18.27","18.7","18.48","18.26","18.34","17.2","18.16","18.18","11.3","11.4","18.12","18.36","18.32","18.9","12.14"],
 "Property-management software later","Emergency priority rules; tenant-privacy rules"),
("Legal practices","H","new-matter enquiries, consultations, case status, document requests, urgent deadlines",
 ["17.2","18.4","18.23","18.9","18.10","18.16","18.18","18.30","18.17","18.41","3.8","18.39","18.47","18.31"],
 "Google Calendar; practice-management tools later","Confidentiality; no legal advice; conflict-check data; privilege cautions"),
("Insurance agencies","E","quotes, policy changes, certificates, claims first notice, billing, renewals",
 ["18.21","18.22","18.10","18.11","18.9","18.16","18.18","18.30","18.17","11.3","11.4","17.2","17.21","18.47","18.45","3.7","18.4","18.2"],
 "Google Calendar; agency-management systems later","Licensing and disclosure rules; no coverage promises; state-specific rules"),
("Tax, accounting and financial advisory","E","consultation booking, document requests, deadlines, status questions, onboarding",
 ["17.2","18.1","18.4","18.9","18.10","18.47","18.16","18.30","18.17","18.41","3.8","18.32","18.29","17.22"],
 "Google Calendar; practice tools later","No tax or financial advice; seasonal peaks; data-security rules"),
("Mortgage and lending","E","new-lead qualification, application status, document requests, rate questions, callbacks",
 ["17.21","18.10","18.9","18.16","18.30","18.17","18.47","18.29","17.2","1.16","18.31","18.42","3.8"],
 "CRM and loan-origination tools later","Lending and disclosure regulations; no rate promises; consent for contact"),
("Banks and credit unions","H","balance questions, card issues, branch hours, disputes, fraud reports",
 ["18.16","3.7","18.7","18.30","3.8","18.41","18.2","18.32","14.1","1.14","18.39","12.14"],
 "Core banking is high-risk; start with branch information and escalation","Strict security and regulation; never move money without strong verification"),
("Restaurants","E","reservations, takeout orders, hours, menu and allergy questions, catering enquiries",
 ["18.24","18.25","18.3","18.34","18.5","18.32","18.2","18.29","18.45","18.10","11.7","18.33"],
 "Google Calendar for reservations; OpenTable, Toast, Square later","Allergy information must be accurate or escalated to staff"),
("Hotels, travel and venues","E","room and event bookings, availability, amenities, changes, group enquiries",
 ["17.2","18.24","18.34","18.10","18.11","18.5","18.31","18.2","12.14","18.29","18.47","18.35","11.7"],
 "Property-management and booking systems later","Cancellation-policy accuracy; multilingual guests"),
("Auto repair and dealerships","E","service scheduling, status, quotes, parts, sales enquiries, tow requests",
 ["17.2","18.1","18.3","18.28","18.11","18.10","18.37","11.7","18.29","18.7","18.2","17.21","18.45"],
 "Google Calendar; shop-management systems later","Quote accuracy; safety-related escalation"),
("Retail, e-commerce and distribution","E","order status, returns, product questions, account and invoice questions, wholesale orders",
 ["18.13","18.14","18.16","11.7","11.3","11.4","18.15","18.10","18.35","18.43","18.2","18.45","18.29"],
 "Order systems and CRMs via API","Read-only order access first; verification before disclosing data"),
("Salons, spas, fitness and studios","H","bookings, class sign-up, memberships, cancellations, pricing",
 ["17.2","18.1","18.3","18.5","18.6","18.34","18.35","18.46","18.2","17.22","18.29","18.45"],
 "Google Calendar; booking platforms later","Cancellation and no-show policies"),
("Education, childcare and schools","H","enrollment enquiries, tours, absences, schedules, fees, closures",
 ["18.34","18.9","18.32","18.18","18.16","18.2","12.14","4.4","18.7","17.22","18.36","18.47"],
 "Student-information systems later","Minor-data protection; verify guardians; emergency procedures"),
("Telecom, ISP and utilities","E","outages, troubleshooting, billing, plan changes, technician visits, routing to support tiers",
 ["11.1","11.2","18.43","11.3","11.4","11.9","11.7","11.8","17.2","18.36","18.37","18.16","3.7","18.45","18.31","1.14","2.2","12.14","18.2"],
 "Existing routing flow in this repo; billing and OSS systems via API","Customer-data verification; consent-based offers; outage accuracy"),
("Logistics, delivery and trucking","H","shipment status, delivery windows, rescheduling, driver contact, claims",
 ["18.13","11.7","17.2","18.37","18.21","18.16","18.36","12.4","18.2","1.14"],
 "Tracking and dispatch APIs later","Accurate status only; no delivery promises not in the system"),
("Nonprofits, faith organisations and government","H","hours, events, donations, service requests, permits, closures, multilingual enquiries",
 ["18.34","18.15","18.32","11.8","11.7","12.14","18.47","18.33","18.2","18.36"],
 "Event and case systems later","Public-service accessibility; language access; records rules"),
("IT support, MSPs and B2B software","H","ticket creation, status, outage reports, password resets (escalate), sales enquiries",
 ["11.8","11.7","18.43","18.7","18.16","3.7","18.10","17.21","18.36","18.39","18.12","17.2"],
 "Ticketing and CRM via API","Never reset credentials by voice without strong verification"),
("Staffing and recruiting","H","candidate screening, interview scheduling, client requests, status questions",
 ["17.2","18.9","18.10","17.21","17.22","12.14","18.5","18.29","18.31","18.42"],
 "Applicant-tracking systems later","Fair-hiring rules; consent for contact"),
]
DEMO = {"Dental practices","Home services: HVAC, plumbing, electrical","Insurance agencies","Telecom, ISP and utilities"}

use = collections.defaultdict(list)
for n,e,c,caps,sy,ru in I:
    for k in set(caps)|set(COMMON):
        use[k].append(n)

def tier(k, count):
    if k in COMMON: return "M"
    return "M" if count>=8 else ("S" if count>=4 else "C")

# ---------- write INDUSTRY_CATALOG.md ----------
out=[]
out.append("# Industry feature catalog\n")
out.append("Written for the product owner and delivery team. Purpose: show which features every industry needs, so each feature is built once and each client gets a configured mix.\n")
out.append("**Evidence tags:** **E** = the industry appeared in Upwork postings or vendor call data collected in `BUSINESS_NEEDS.md`. **H** = hypothesis from general knowledge; confirm with a client call before investing. Call types, systems and rules below are my proposals, not verified requirements. Compliance notes are flags for counsel, not legal advice.\n")
out.append(f"Counts: {len(I)} industries, {len(CAP)} capabilities ({len(BASE)} already in `FEATURES.md`, {len(NEW)} new in its section 18).\n")
out.append("## 1. Every business gets these (core pack)\n")
out.append("| ID | Capability |\n|---|---|")
for k in COMMON:
    nm = CAP.get(k) or {"17.5":"AI disclosure at call start","6.1":"Recording consent line","1.18":"Message taking","14.1":"Handoff with reason and summary","17.13":"Escalation rules","1.19":"Hours and after-hours routing","4.4":"FAQ / knowledge base","12.4":"Capture and read back","1.8":"Transfer","18.38":"Pronunciation / glossary","18.44":"Knowledge ingestion"}[k]
    out.append(f"| {k} | {nm} |")
out.append("")
out.append("## 2. Industry packs\n")
for n,e,c,caps,sy,ru in I:
    extra=[k for k in caps if k not in COMMON]
    out.append(f"### {n} [{e}]")
    out.append(f"- **Typical calls:** {c}.")
    out.append(f"- **Capabilities beyond the core pack:** " + "; ".join(f"{k} {CAP[k]}" for k in extra) + ".")
    out.append(f"- **Systems to connect:** {sy}.")
    out.append(f"- **Special rules:** {ru}.\n")
out.append("## 3. Reuse: build these first\n")
out.append("Industries using each capability, most shared first (core pack excluded). This ordering sets the build priority.\n")
out.append("| Rank | ID | Capability | Industries | Tier |\n|---|---|---|---|---|")
ranked = sorted([(len(v),k) for k,v in use.items() if k not in COMMON], reverse=True)
for r,(cnt,k) in enumerate(ranked,1):
    out.append(f"| {r} | {k} | {CAP[k]} | {cnt} of {len(I)} | {tier(k,cnt)} |")
out.append("\nTier rule: core pack = M; used by 8 or more industries = M; 4 to 7 = S; fewer = C.\n")

# demo coverage
demo_caps=set(COMMON)
for n,e,c,caps,sy,ru in I:
    if n in DEMO: demo_caps|=set(caps)
top=[k for cnt,k in ranked[:20]]
covered=[k for k in top if k in demo_caps]
out.append("## 4. First demo (2 weeks): four industry personas\n")
out.append("Chosen to cover different capability families: scheduling (dental), emergency triage and dispatch (home services), structured intake and verification (insurance), and routing plus troubleshooting (telecom, the existing flow in this repo).\n")
out.append(f"Together with the core pack they use {len(demo_caps)} of {len(CAP)} capabilities and cover **{len(covered)} of the 20 most-shared capabilities** (by the ranking above). Not covered: " + (", ".join(f"{k} {CAP[k]}" for k in top if k not in demo_caps) or "none") + ".\n")
out.append("### Two-week scope (rough estimate, one developer)\n")
out.append("""| Days | Work | Catalog IDs |
|---|---|---|
| 1-2 | Fix P0 items from `TODO.md`: duplicate-transfer guard, structured transfer results, LiveKit timeouts. Run the test suite | 1.9, 1.10, 1.11 |
| 2-5 | **Business profile loader**: one config file per business (name, greeting, hours, FAQs, transfer targets, languages, escalation rules, persona); profile chosen by dialed number | new |
| 3-6 | Hours and after-hours, message taking saved before confirming, FAQ tool, disclosure and consent lines, handoff with reason and summary | 1.18, 1.19, 4.4, 17.5, 6.1, 14.1 |
| 5-9 | **Google Calendar booking**: availability, book, move, cancel, with confirmation read-back; service durations; per-provider calendars | 17.2, 18.1, 18.3, 12.4 |
| 7-10 | Persona features: emergency triage (dental, home services), structured intake (insurance claims), new vs existing branching, recurring/dispatch stub (home services), troubleshooting script (telecom) | 18.4, 18.7, 18.8, 18.9, 18.21, 18.43 |
| 9-11 | Demo number: persona menu, per-call time cap, daily cost cap, spam guard, transcripts and call summary to email | 17.8, 17.14 |
| 11-13 | Acceptance test pack: about 30 scripted calls per persona, routing accuracy, latency, outage drill; record measured results | 17.16 |
| 13-14 | Rehearsal, recordings, portfolio page, buffer | none |

**Risks to the 2-week target:**
- Google Calendar: a service account on your own calendar works for the demo. Client calendars in production need OAuth consent and, for sensitive scopes, Google app verification, which can take time. Check Google's current requirements before promising client onboarding dates.
- Phone number provisioning and any carrier registration take lead time; start this on day 1.
- Speech and model behavior vary by provider; measure before you quote latency.
- Scope: four personas in two weeks is tight. If it slips, ship two (dental and home services) and treat insurance and telecom as follow-ups.
""")
open(DOCS+"02-product/INDUSTRY_CATALOG.md","w").write("\n".join(out)+"\n")

# ---------- append section 18 to FEATURES.md and recount ----------
p=DOCS+"02-product/FEATURES.md"
s=open(p).read()
if "## 18." in s:
    s=s[:s.index("## 18.")]+s[s.index("## Counts"):]
rows=["## 18. Cross-industry capabilities (see `INDUSTRY_CATALOG.md`)\n",
      "Reusable building blocks that industry packs combine. Tier is set by how many of the 26 industries use the capability.\n",
      "| # | Feature | Status | Source | Tier |","|---|---|---|---|---|"]
for k,nm in NEW:
    rows.append(f"| {k} | {nm} | ❌ | industry packs | {tier(k,len(use[k]))} |")
rows.append("")
i=s.index("## Counts")
s=s[:i]+"\n".join(rows)+"\n"+s[i:]
r=[l for l in s.splitlines() if re.match(r'^\| \d+\.\d+ ',l)]
ok=sum('| ✅' in l for l in r); part=sum('| ◐' in l for l in r); tot=len(r)
s=re.sub(r"\| ✅ built \| \d+ \|\n\| ◐ partial \| \d+ \|\n\| ❌ not started \| \d+ \|\n\| \*\*Total\*\* \| \*\*\d+\*\* \|",
 f"| ✅ built | {ok} |\n| ◐ partial | {part} |\n| ❌ not started | {tot-ok-part} |\n| **Total** | **{tot}** |",s)
open(p,"w").write(s)
print("features",tot,ok,part,tot-ok-part)
print("industries",len(I),"caps",len(CAP))
print("top",[(k,c) for c,k in ranked[:10]])
print("demo covers",len(covered),"of 20; missing",[k for k in top if k not in demo_caps])
missing=[k for n,e,c,caps,sy,ru in I for k in caps if k not in CAP]
print("unknown ids",missing)
