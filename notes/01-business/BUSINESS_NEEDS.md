---
tags: [research, business]
---

# What businesses want from a voice assistant

Research date: 2026-12-12. Written for the product owner, to decide what to build for business customers.

## How reliable this is
| Source | What I read | Weight |
|---|---|---|
| **Upwork job posts** (about 25 seen, 3 read in full) | What buyers write when they are about to pay for a voice agent | Strongest: real buyers, real acceptance criteria |
| **Vendor write-ups with call data** (Dograh, VoiceFleet, Autor/Loquent) | Failure causes and call mix from deployed systems | Medium: self-reported, no methods, vendors sell the product |
| **Forum and aggregator summaries** | Caller complaints | Weak: secondhand |

Gaps: I found **no primary Reddit or X threads**; searches returned vendor posts that summarize them. The Jobber community pages returned HTTP 403. Statements about Reddit below come from those summaries, so treat them as unconfirmed.

## 1. What buyers ask for (Upwork)

Common requests in the postings I saw:
- **Inbound AI receptionist** that books, reschedules and cancels through the business's own software. A UK dental operator wants its booking tools "fixed and hardened" (availability, booking, moving, cancelling) and its shared agent "easy to repeat for new practices".
- **Speed to lead.** A Dutch agency wants agents that "call inbound leads within 60 seconds, qualify them and book appointments", plus confirmations, reminders, no-show follow-up and database reactivation.
- **FAQ from a knowledge base, live transfer, voicemail detection, CRM and calendar integration, reporting dashboards.**
- **Outbound follow-up calling** (e.g. a county-clerk follow-up agent, fixed price about $300).
- **Text and WhatsApp booking assistants** for clinics, in English and Arabic, alongside or instead of voice.
- **Industries:** dental and aesthetic clinics, tax preparers, insurance agencies, restaurants, estate agents, home services, e-commerce and distribution, automotive.

### The most detailed posting (3CX phone system, Australian distributor, $2,000 fixed)
This buyer wrote acceptance tests. They show what a serious business expects:
- Understand intent **without numbered menus**; route to up to six destinations and to specific staff.
- **At least 90% correct routing** over 30 agreed test calls, covering interruptions, noise and accents.
- **Median response latency of 2 seconds or less.**
- Business hours, after-hours and overflow handling; answers from a supplied knowledge base.
- **Identify as an automated assistant; allow a human handoff at any time; take a message when staff are unavailable; safe fallback routing during an AI outage.**
- **Management can update instructions and routing** without a developer.
- Read-only, authenticated order-status lookup, with **caller verification before any data is disclosed**, rate limits, logging, and "no invented information and no unsupported delivery commitments".
- Call transcripts, summaries and sentiment visible to managers; recording permissions and retention configured.
- **Commercial terms:** costs quoted at 1,000, 5,000 and 10,000 AI minutes a month; **no developer-owned subscriptions, all accounts and credentials stay with the client**; recurring costs disclosed up front; backups and rollback; 30 days of defect fixes.

### The Dutch agency posting (long-term partner)
- Dutch-language voice with low latency; Dutch phone numbers and call forwarding.
- **GDPR: EU data hosting, data minimisation, a sub-processor agreement.**
- **AI disclosure at the start of every call** (the post cites EU AI Act Article 50; I did not check the legal claim).
- A reusable system template deployed per client, "2 to 4 per month".
- Applicants must supply a **live voice agent demo** the client will call.

### Other signals
- A company with a CRM and voice platform is hiring a **penetration test** because "enterprise clients need an assessment".
- Voice-agent **testers** (native French speakers) are being hired to run simulated customer calls.
- A buyer with 173 proposals says they "do NOT want to build something from scratch" and prefer something already built. Posted hourly rates run about $10 to $40; fixed prices run from under $100 to $2,000, with most voice-agent builds at $300 to $2,000. The low end is crowded; buyers differentiate on proof (demos, references), integrations and reliability.

## 2. What deployed systems show (vendor data, self-reported)

**Call mix** (VoiceFleet, about 180,000 calls across deployments): booking about 40%, FAQ about 25%, reschedule or cancel about 15%, complex needing a human about 10%, spam or robocalls about 10%. They say **after-hours coverage "was the real product"** (voicemail converts "at roughly 0%"; one dental example: about 12 after-hours calls a day, 4 to 6 bookings a week).

**Healthcare intents** (Autor/Loquent, 10,000 calls, 14 clinics): booking 31%, confirm or change 24%, cancel 11%, insurance and billing 7%; the four total 73%.

**Why calls fail** (Dograh, about 10,000 calls; categories overlap and no denominator is given):
| Cause | Share of problem calls |
|---|---|
| Speech recognition errors (phone audio, accents) | about 38% |
| First 8 seconds (greeting delay, barge-in) | about 34% |
| Interruption handling | about 28% |
| Long silences | about 22% |
| Slow tool calls | about 19% |
| Model errors (hallucination, drift) | about 15% |
| **Broken escalation to a human** | about 11% (called the most consequential) |

The Dograh authors' conclusion: failures cluster at transitions, and "the LLM was rarely the problem".

**Latency** (two vendors agree): callers tolerate about 1.2 s or less; drop-off rises up to 1.8 s and then falls off a cliff. VoiceFleet cut p95 latency from about 1,800 ms to about 650 ms and reports callers staying on the line rose from 72% to 91%. The 3CX buyer's own target is 2 s median.

**Robotic wording hurts even when the answer is right.** Loquent: in 34% of calls where the first answer was correct, callers still asked for a human, citing robotic follow-ups ("Is there anything else I can help you with today?") and menu-style lists. After rewriting, human requests after a correct answer fell from 34% to 12%.

**Narrow beats general.** Loquent's advice: build a few tightly scoped flows with clean handoff, rather than a general chatbot; escalate after two confused exchanges; about 6% of callers deliberately try to break the bot.

**Integration is the moat.** VoiceFleet names practice and booking software (Dentrix, OpenTable, ServiceTitan) as the competitive advantage. A summarized r/AI_Agents post (via AI Weekly) says demos pass but agents "frequently fail to write valid structured data back" to CRM and ticketing, so staff re-enter data by hand.

**Caller sentiment** (forum and aggregator summaries, unverified): callers hang up when they hear an AI; loops with no route to a person are the top complaint; angry callers should go to a human by default; staged rollout beats switching on all calls on day one.

## 3. What this means for the product

A business buys outcomes, not a model:
1. **Recovered revenue:** answer every call, especially after hours, and book.
2. **Trust:** it never traps a caller, never invents facts, always has a human exit.
3. **Fit:** it works with their phone system and booking or CRM software, and writes data back cleanly.
4. **Control:** they own the accounts, see costs, read transcripts and summaries, and change instructions themselves.
5. **Safety:** disclosure, consent, data residency, security assessment, and a fallback when the AI or platform is down.
6. **Fast, repeatable setup** per business.

The current project covers verified routing and fallbacks, which maps to trust and safety. It lacks booking, FAQ, after-hours handling, writeback, dashboards, owner controls and onboarding.

### Features added to the catalog from this research
See section 17 of [FEATURES.md](../02-product/FEATURES.md). The biggest changes in priority:
- **After-hours coverage and message taking** become the lead feature, not an extra.
- **Booking with writeback** (availability, book, move, cancel) with confirmation and clean structured data.
- **Latency budget and first-8-seconds design**: cached greeting, short, no barge-in for the first few seconds.
- **Escalation as a first-class path**: any phrasing of "person", after two confused exchanges, angry callers.
- **Natural wording audit**: no reflexive "anything else?"; no menu-style capability lists.
- **Spam and robocall filtering.**
- **Acceptance test pack** a buyer can run before go-live (e.g. 30 scripted calls, routing accuracy, latency, outage drill).
- **Shadow mode and staged rollout.**
- **Owner-controlled accounts and keys, cost per minute and a monthly estimate.**
- **Management console** for instructions, hours and routing without code.
- **Outbound speed-to-lead** (call a new lead within a minute) and reminders.
- **Text and WhatsApp** alongside voice.

### Positioning suggestion
The low end of the market is crowded and cheap. A defensible position is "the reliable, verified, compliant receptionist": strong fallbacks, caller verification before data is shared, clean writeback, audit trail and an acceptance test buyers can run. That is also where the current code is strongest.

## 4. Open questions for you
1. Which one or two verticals first (dental, home services, insurance, telecom)? Integrations and call mix differ.
2. Sell as a hosted service per business, or as software agencies deploy for their clients? The Upwork demand is largely agencies.
3. Which regions? EU and Canada add data-residency and disclosure requirements.
4. Voice only, or voice plus text and WhatsApp?

## Related
[FEATURES](../02-product/FEATURES.md) · [INDUSTRY_CATALOG](../02-product/INDUSTRY_CATALOG.md) · [PORTFOLIO_AND_AGENCY_PLAN](PORTFOLIO_AND_AGENCY_PLAN.md) · [BUILD_PLAN](../03-plan/BUILD_PLAN.md) · [BUSINESS_INDEX](BUSINESS_INDEX.md)
