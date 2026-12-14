---
tags: [operations, compliance]
---

# Compliance and regional review

**This is an engineering checklist, not legal advice.** Each client should have counsel confirm the rules for their business and place. What the code does about each item is stated; what it cannot do is stated too.

## What the code enforces everywhere
- AI disclosure and recording-consent lines before the greeting, per profile (`disclosure`). A caller who objects to recording is continued unrecorded or handed to a person, per profile.
- No phone numbers, card numbers, PINs or health details in logs. `security.mask_pii` masks card numbers (Luhn), national IDs, emails and long digit runs in transcripts, summaries and traces.
- A caller who starts reading a card number is told to stop and offered a pay-by-link instead. Recording is **not** paused: this repo starts no recording, so if the carrier or LiveKit is set to record, pausing it is the operator's job (feature 18.41 is not built).
- Retention per store (`retention.*_days`, 0 = not kept), purge job (`scripts/retention.py`), export and erase of one caller (`src/retention.py`). Erase keeps the do-not-call entry and consent proof, which the law requires you to keep.
- An audit log of who read or changed what (`data/audit/`).

## United States
- **TCPA / FCC (outbound).** Prior express written consent for marketing calls and texts using automated technology; the FCC treats AI-generated voices as artificial voices. The outbound scheduler only calls numbers in a campaign list you load, checks the do-not-call list at answer time, never calls outside 08:00 to 21:00 callee-local time, and ends on any opt-out phrase. It does **not** check the national Do Not Call registry or prove consent; that is the client's duty and needs a registry subscription. Use reminders for existing customers first; get counsel before cold or "database reactivation" campaigns.
- **State recording laws.** Several states need all-party consent. The default is the consent line in `disclosure.recording_line`.
- **HIPAA** (dental, clinic). A client that is a covered entity needs a BAA with every vendor that handles health information: the model provider, LiveKit hosting, the carrier, the calendar and SMS vendors. This repo is not HIPAA-certified. The assistant gives no medical advice, the SMS summary is a fixed recap built from what was done (not call content), and the intake `sensitive` fields are not read back. Do not enable health-detail intakes for a client until the BAAs exist.
- **Emergency numbers.** The scripted safety line gives 911 and 988 for US profiles; it does not place a call to emergency services.

## Canada
CASL for texts and email (express or implied consent, unsubscribe), the CRTC unsolicited-telecommunications rules for outbound calls, PIPEDA and Quebec Law 25 for personal data (consent, a named privacy officer, data stays accessible to the person).

## European Union
- **GDPR.** Lawful basis for each purpose (call handling: contract or legitimate interest; recording and marketing: consent). Data minimization (the runtime keeps counts, codes and short summaries), retention limits, export and erasure on request (built), a record of processing and sub-processor list (template in [EU hosting](EU_HOSTING.md)). A caller is told they speak with an AI (EU AI Act transparency).
- **Transfers.** Speech goes to the model provider. Using a US provider needs a transfer mechanism (SCCs, the EU-US Data Privacy Framework if the provider is certified) and often a DPA; confirm each provider's EU processing options before selling to an EU client.
- **ePrivacy / PECR (UK).** Electronic marketing needs consent; live-call marketing is checked against the TPS.

## United Kingdom and Australia
UK GDPR and PECR as above, plus Ofcom's rules on silent and abandoned calls. Australia: the Privacy Act and APPs, the Do Not Call Register Act, the Spam Act for texts, state surveillance laws on recording.

## Middle East
UAE PDPL and the free-zone regimes (DIFC, ADGM), Saudi PDPL (data localisation for some data), and telecom rules that restrict VoIP and call recording in some countries. Check the carrier and the hosting region before promising anything. The Arabic phrase sets and right-to-left handling are **not built**.

## Languages
Spanish and French phrases for hold, goodbye, asking for a person, anger and crisis are a first pass (`evals/languages/es_fr.yaml`) written without a native speaker. A native speaker must review them, and test calls with real accents must pass before a client relies on them (feature 17.27).

## Related
[Security pack](SECURITY_PACK.md) · [EU hosting](EU_HOSTING.md) · [Runbook](RUNBOOK.md)
