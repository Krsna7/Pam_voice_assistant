---
tags: [operations, compliance, hosting]
---

# EU hosting and sub-processors

For a client that needs its data to stay in the EU. Nothing here has been deployed; it is the plan and the template.

## What has to be in the EU
| Part | Where personal data lives | EU option |
|---|---|---|
| Call media and signalling | LiveKit | self-host LiveKit in an EU region (compose file in `config/`), or LiveKit Cloud's EU region if offered for your plan (check) |
| The worker and portal | our servers | an EU region of any cloud |
| Message, call, booking, caller files | `data/` on the worker host | an encrypted volume in the same EU region |
| Speech model | the model provider | **the open question.** Check each provider's EU processing: Gemini on Vertex AI in an EU region, OpenAI's EU data residency (eligible API customers, check which models), Bedrock in an EU region for Nova. A provider with no EU option cannot be used for an EU-only client |
| Telephony | the carrier | an EU number from an EU carrier, with EU signalling |
| SMS, email, calendar | the client's vendors | the client's own accounts, in their region |

## Sub-processor list template
Give each client a copy, filled in for that client, and tell them before a change.

| Sub-processor | Purpose | Data | Region | Transfer mechanism | DPA signed |
|---|---|---|---|---|---|
| (hosting provider) | runs the worker and portal | call records, messages | EU | none (EU) | |
| LiveKit | real-time audio | call audio in transit | EU | none (EU) / SCCs | |
| (model provider) | speech understanding and voice | call audio and text | check | check | |
| (carrier) | phone connectivity | caller number, audio | EU | none (EU) | |
| (SMS / email vendor) | follow-ups | recipient number or address, text | check | check | |

## Controls to promise only if true
Encryption in transit (TLS, SRTP) and at rest (disk or volume encryption: **not** done by this code); access limited to named people; the audit log; retention limits; export and erase on request; breach notice within 72 hours to the controller (an operational process, not in this repo).

## Related
[Compliance](COMPLIANCE.md) · [Security pack](SECURITY_PACK.md)
