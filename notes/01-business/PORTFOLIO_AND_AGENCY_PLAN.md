---
tags: [plan, business]
---

# Portfolio project and agency plan

Written for the founder of a voice-assistant agency. Goal: one common, reusable project that proves you can serve any business's voice-assistant need, shown on Upwork, and that doubles as the agency's delivery platform.

**Context:** US first; Canada, EU, UK, Australia and the Middle East soon after; voice only for now.
**Basis:** `notes/01-business/BUSINESS_NEEDS.md` (what buyers ask for) and `notes/02-product/FEATURES.md` (feature catalog). Estimates below are my rough guesses, not measured.

## 0. Do this first: de-brand the code
`src/prompt.py` and `src/tools.py` contain **Frontier's name and the "My Premium Tech Pro" call script**, and that code is in the pushed GitHub repo. If this is a client's or employer's work, you may not be free to show it. Before it becomes a portfolio piece:
1. Check you have permission to show it. If unsure, make the repo private.
2. Replace the script with a fictional business and rebuild the portfolio on that.
3. Keep the technique (verification, gated transfers, fallbacks), not the client's wording.

## 1. The portfolio project: one platform, several businesses

**Name it as a product**, not a client job, e.g. "Voice Receptionist Platform". One codebase; each business is a **profile** (a config file), not new code.

A business profile holds: name and greeting, hours and holidays, services and FAQs, booking connector, transfer targets, spoken languages, voice, consent and disclosure lines, escalation rules, and region.

**The demo that wins Upwork jobs** (buyers write "we will call your live demo ourselves"):
- One US phone number. The caller chooses an industry ("dental, home services, insurance"), and the agent becomes that business using its profile.
- A short recording of each persona's call, a one-page architecture diagram, and a **results page from real test runs** (never invented numbers).
- A public, sanitized GitHub repo, and an Upwork portfolio item with these links.

**Pick three demo personas** that match Upwork demand (dental or clinic, home services such as HVAC or plumbing, and insurance or tax). Restaurants are common but lower value. Tell me if you want different ones.

## 2. What "caters all voice assistant needs" means
The platform must show these capabilities. Each maps to catalog rows.

| Need | What to show | Catalog |
|---|---|---|
| Answer every call, after hours too | Hours-aware greeting, take a message, book | 1.19, 17.1 |
| Book, move, cancel | One calendar connector first (Google Calendar or Cal.com), with confirmation | 17.2, 17.28 |
| FAQs | Knowledge base per business | 4.4, 11.14 |
| Route and transfer | Verified routing, transfer with reason, fallback number | 1.8 to 1.14, 14.1 |
| Always a human exit | Escalate on request, anger, or two confused exchanges | 17.13 |
| Fast and natural | Latency budget, cached greeting, wording audit | 17.7, 17.8, 17.12 |
| Safe | AI disclosure, consent line, verification before data | 6.1, 6.2, 17.5 |
| Outage safety | Forward to a human line if the AI or platform fails | 17.4 |
| Owner control | Owner edits hours, FAQs, transfer targets without a developer | 17.19 |
| Proof | Transcripts, summary, sentiment, per-minute cost | 7.2, 17.18, 17.20 |
| Test before go-live | Scripted-call acceptance pack | 17.16 |
| Outbound | Speed-to-lead and reminders (later phase) | 17.21, 17.22 |

## 3. Build phases
Effort is a rough guess for one developer.

**Phase 0: foundation (about 1 week).** De-brand. Fix the P0 items in `TODO.md` (duplicate-transfer guard, timeouts, structured transfer results). Run the existing tests and record the result.

**Phase 1: core receptionist (3 to 5 weeks).**
- Business profile loader and per-call profile selection (by dialed number or job metadata).
- Hours, after-hours, message taking, FAQ lookup.
- Calendar booking with confirmation and clean writeback.
- Disclosure and consent lines; transcripts and summaries; escalation rules; spam filter.
- DTMF as a fallback input.
- Latency monitoring and the first-seconds design.

**Phase 2: three vertical profiles and the demo (2 to 3 weeks).** Profiles, scripts, test calls, recordings, the demo number with per-call time and cost caps, and the acceptance test pack with a published results page.

**Phase 3: agency delivery kit (2 to 3 weeks).** A per-client deploy script, client-owned provider accounts (their LiveKit, Twilio and model keys), a simple owner console or at least a config repo with validation, monitoring and alerts, an onboarding checklist and a handover document.

**Phase 4: outbound and more connectors.** Speed-to-lead, reminders, voicemail detection, more booking and CRM connectors. Outbound in the US needs a compliance review first (see section 5).

## 4. Built for expansion from day one
Voice only for now, but make these choices now so each new region is configuration, not a rewrite:
- **Phone numbers:** `normalize_phone_number` and the backend are **US/Canada-only**. Replace with E.164 handling plus a per-region rule table.
- **Language and voice per profile:** language, voice and speech-recognition vocabulary are profile fields. Arabic, French (Canada), Spanish and Dutch each need real native-speaker test calls.
- **Region settings per profile:** time zone, holidays, number format, consent and disclosure wording, data-residency choice, carrier.
- **Channel interface:** keep a clean boundary between "conversation" and "telephony" so SMS or WhatsApp can be added later. Do not build them now.
- **Provider abstraction:** keep the four-model setup, since some languages and regions will favor different models.
- **Compliance as data:** consent, disclosure and retention rules are per-region config with a reviewed text for each.

## 5. Compliance by market (flags, not legal advice; get local counsel)
| Market | Things to review |
|---|---|
| **US** | Call-recording consent varies by state (some require all parties); TCPA rules for outbound and automated calls; HIPAA if you handle patient data in dental or clinic profiles (needs agreements with every vendor that touches it, so do not claim HIPAA compliance until that is done); state AI-disclosure laws are emerging |
| **Canada** | Federal and provincial privacy law, do-not-call rules, French-language expectations in Quebec |
| **EU** | GDPR (hosting, processor agreements, retention), AI-system disclosure rules, call-recording consent per country |
| **UK** | UK GDPR and call-recording rules, telemarketing preference rules |
| **Australia** | Privacy Act, Do Not Call Register, recording and listening-device laws vary by state |
| **Middle East** | Differs by country (e.g. data-localization and telecom licensing in several Gulf states); Arabic dialect handling; check carrier and number rules before promising service |

## 6. Agency model on Upwork
- **Listing keywords buyers use:** Retell, Vapi, LiveKit, Pipecat, Twilio, Telnyx, n8n, 3CX, AI receptionist, appointment booking, CRM integration. Many buyers search platform names, so state that you deploy on their preferred stack or on your own.
- **Packages (suggested starting points to test, not market facts):** a fixed-price receptionist setup with an acceptance test, a monthly care plan (monitoring, edits, review of flagged calls), and add-ons (a new connector, a new language). The low end is crowded, so sell the acceptance test, the fallbacks and the audit trail.
- **Proposals:** lead with the live demo number, then a short answer to each question the buyer asked. Postings often require a demo recording and cost estimates at 1k, 5k and 10k minutes.
- **Client ownership:** each client owns their accounts and keys; you manage them through a secrets store. Disclose recurring costs up front. Offer a 30-day fix window.
- **Pricing the service:** compute cost per minute from real measured usage before quoting. I have not measured it.

## 7. Risks
- **Confidentiality:** Frontier wording in the repo (section 0).
- **Demo abuse and cost:** a public number invites spam and long calls. Add per-call and per-day caps, a short allow-list of demo personas, and alerts.
- **Overclaiming:** publish only measured results; label demo data as demo.
- **Health data:** dental and clinic personas need privacy review before real patient data.
- **Platform dependence:** all four speech providers change quickly; pin versions and keep the A/B harness.
- **Support load:** an agency lives on retention, so monitoring and review of flagged calls must be built in.

## 8. Decisions I need from you
1. May this code and the Frontier script be shown publicly? If not, I de-brand first.
2. Which three demo personas?
3. Hosted service you run for clients, or software you hand over, or both?
4. Which booking system first: Google Calendar and Cal.com (general), or a specific one such as a dental practice system?
5. Budget and timeline for the first demo number?

## Related
[BUSINESS_NEEDS](BUSINESS_NEEDS.md) · [FEATURES](../02-product/FEATURES.md) · [INDUSTRY_CATALOG](../02-product/INDUSTRY_CATALOG.md) · [BUILD_PLAN](../03-plan/BUILD_PLAN.md) · [PROGRESS](../03-plan/PROGRESS.md) · [BUSINESS_INDEX](BUSINESS_INDEX.md)
