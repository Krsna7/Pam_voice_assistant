---
tags: [plan, industries]
---

# Industry feature catalog

Written for the product owner and delivery team. Purpose: show which features every industry needs, so each feature is built once and each client gets a configured mix.

**Evidence tags:** **E** = the industry appeared in Upwork postings or vendor call data collected in `BUSINESS_NEEDS.md`. **H** = hypothesis from general knowledge; confirm with a client call before investing. Call types, systems and rules below are my proposals, not verified requirements. Compliance notes are flags for counsel, not legal advice.

Counts: 26 industries, 76 capabilities (28 already in `FEATURES.md`, 48 new in its section 18).

## 1. Every business gets these (core pack)

| ID | Capability |
|---|---|
| 17.5 | AI disclosure at call start |
| 6.1 | Recording consent line |
| 1.18 | Message taking (saved before confirming) |
| 14.1 | Reason + summary passed to the human |
| 17.13 | Escalate on request, anger, or two confused exchanges |
| 1.19 | Business hours and after-hours routing |
| 4.4 | FAQ / knowledge-base answers |
| 12.4 | Capture and read back numbers, dates, addresses |
| 1.8 | Cold transfer to a person/department |
| 18.38 | Pronunciation and glossary dictionary per business |
| 18.44 | Per-business knowledge ingestion (documents, website) into FAQs |

## 2. Industry packs

### Dental practices [E]
- **Typical calls:** new-patient and existing bookings, reschedule or cancel, toothache emergencies, insurance questions, balance, recall reminders.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.4 New vs existing customer branching; 18.5 Waitlist and cancellation backfill; 18.7 Emergency and urgent triage with immediate escalation; 18.8 Emergency-services redirect script, region-aware; 18.20 Insurance and plan-acceptance questions, with coverage details captured; 18.46 Appointment-prep instructions read out after booking; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.2 Multi-location: per-location hours, numbers and routing; 3.8 PII masking in logs and model input; 18.29 Caller history recognition (welcome back, last visit); 3.7 Step-up verification for sensitive actions.
- **Systems to connect:** Google Calendar first; Dentrix, Eaglesoft, Open Dental later.
- **Special rules:** HIPAA if health data is stored; no clinical advice; emergency redirect.

### Medical clinics and specialists [E]
- **Typical calls:** appointments, refill requests, test-result questions, referrals, billing, urgent symptoms.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.4 New vs existing customer branching; 18.5 Waitlist and cancellation backfill; 18.7 Emergency and urgent triage with immediate escalation; 18.8 Emergency-services redirect script, region-aware; 18.19 Refill and renewal requests captured without advice; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.18 Caller acting on behalf of someone else (authorized-person rules); 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 18.20 Insurance and plan-acceptance questions, with coverage details captured; 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.2 Multi-location: per-location hours, numbers and routing; 3.8 PII masking in logs and model input; 18.29 Caller history recognition (welcome back, last visit); 12.14 Multiple languages; 3.7 Step-up verification for sensitive actions.
- **Systems to connect:** Google Calendar; EHR scheduling APIs later.
- **Special rules:** HIPAA; never give medical advice; urgent symptoms go to a human or emergency services.

### Aesthetic, med-spa and wellness [E]
- **Typical calls:** consultations, treatment bookings, pricing and packages, aftercare questions, memberships.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.4 New vs existing customer branching; 18.5 Waitlist and cancellation backfill; 18.35 Membership and subscription changes; 18.46 Appointment-prep instructions read out after booking; 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.2 Multi-location: per-location hours, numbers and routing; 18.29 Caller history recognition (welcome back, last visit); 18.10 Lead qualification and scoring, routed to the right person; 18.45 Consent-based offer and upsell flows.
- **Systems to connect:** Google Calendar; booking suites later.
- **Special rules:** Health-data privacy; no medical claims.

### Mental health and therapy [H]
- **Typical calls:** intake requests, scheduling, insurance, crisis situations, cancellations.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.4 New vs existing customer branching; 18.9 Structured intake with validation and conditional questions; 18.7 Emergency and urgent triage with immediate escalation; 18.8 Emergency-services redirect script, region-aware; 18.20 Insurance and plan-acceptance questions, with coverage details captured; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 18.6 Recurring appointments and series; 17.22 Reminders, no-show follow-up, reactivation (outbound); 3.8 PII masking in logs and model input; 18.41 Recording pause during sensitive capture.
- **Systems to connect:** Google Calendar; practice-management tools later.
- **Special rules:** Strict privacy; crisis lines and human escalation; never advise.

### Veterinary clinics [H]
- **Typical calls:** appointments, vaccine and refill requests, urgent pet emergencies, boarding, billing.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.4 New vs existing customer branching; 18.5 Waitlist and cancellation backfill; 18.7 Emergency and urgent triage with immediate escalation; 18.8 Emergency-services redirect script, region-aware; 18.19 Refill and renewal requests captured without advice; 18.29 Caller history recognition (welcome back, last visit); 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.2 Multi-location: per-location hours, numbers and routing; 18.46 Appointment-prep instructions read out after booking; 18.48 After-hours on-call escalation for true emergencies only.
- **Systems to connect:** Google Calendar; practice software later.
- **Special rules:** Emergency after-hours handoff; no veterinary advice.

### Pharmacies [H]
- **Typical calls:** refill status, hours, stock questions, transfer requests, delivery.
- **Capabilities beyond the core pack:** 18.19 Refill and renewal requests captured without advice; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.18 Caller acting on behalf of someone else (authorized-person rules); 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 18.13 Order status lookup (read-only, verified); 18.2 Multi-location: per-location hours, numbers and routing; 3.8 PII masking in logs and model input; 18.32 Closure, holiday and emergency-banner announcements; 1.16 Callback request.
- **Systems to connect:** Pharmacy systems later.
- **Special rules:** Health-data privacy; no dosage advice.

### Home services: HVAC, plumbing, electrical [E]
- **Typical calls:** emergency calls, quote requests, scheduling, technician ETA, billing.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.4 New vs existing customer branching; 18.7 Emergency and urgent triage with immediate escalation; 18.8 Emergency-services redirect script, region-aware; 18.11 Quote or estimate request with callback scheduling; 18.12 Dispatch: on-call paging and job creation in field-service software; 18.37 Arrival-window notifications (outbound); 18.48 After-hours on-call escalation for true emergencies only; 18.10 Lead qualification and scoring, routed to the right person; 18.27 Maintenance request intake with priority rules; 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.45 Consent-based offer and upsell flows; 18.29 Caller history recognition (welcome back, last visit); 11.3 Billing questions; 18.31 VIP and priority-caller routing; 1.16 Callback request.
- **Systems to connect:** Google Calendar; ServiceTitan, Housecall Pro, Jobber later.
- **Special rules:** Emergency triage (gas, flooding, no heat); after-hours on-call paging.

### Cleaning, landscaping, pest control and waste [E]
- **Typical calls:** quotes, recurring service, reschedule, missed pickup, billing.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.6 Recurring appointments and series; 18.11 Quote or estimate request with callback scheduling; 18.12 Dispatch: on-call paging and job creation in field-service software; 18.37 Arrival-window notifications (outbound); 18.10 Lead qualification and scoring, routed to the right person; 18.35 Membership and subscription changes; 11.3 Billing questions; 11.7 Order / ticket / case status; 18.27 Maintenance request intake with priority rules; 18.36 Outage and incident announcements; 18.2 Multi-location: per-location hours, numbers and routing.
- **Systems to connect:** Google Calendar; field-service tools later.
- **Special rules:** Service-area checks; recurring schedules.

### Real estate sales and agencies [E]
- **Typical calls:** property enquiries, viewings, valuations, buyer or seller lead capture, agent routing.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.26 Property inquiry and showing scheduling; 18.10 Lead qualification and scoring, routed to the right person; 17.21 Speed-to-lead outbound; 18.9 Structured intake with validation and conditional questions; 18.31 VIP and priority-caller routing; 18.39 Presence-aware transfer (only to staff who are available); 18.4 New vs existing customer branching; 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.2 Multi-location: per-location hours, numbers and routing; 18.29 Caller history recognition (welcome back, last visit); 18.45 Consent-based offer and upsell flows.
- **Systems to connect:** Google Calendar; CRM and listing systems later.
- **Special rules:** Fair-housing wording; no pricing promises.

### Property management and leasing [H]
- **Typical calls:** maintenance requests, rent questions, leasing tours, emergencies, lockouts.
- **Capabilities beyond the core pack:** 18.27 Maintenance request intake with priority rules; 18.7 Emergency and urgent triage with immediate escalation; 18.48 After-hours on-call escalation for true emergencies only; 18.26 Property inquiry and showing scheduling; 18.34 Class, event and tour registration; 17.2 Booking with writeback (availability, book, move, cancel); 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.18 Caller acting on behalf of someone else (authorized-person rules); 11.3 Billing questions; 11.4 Take a payment by phone; 18.12 Dispatch: on-call paging and job creation in field-service software; 18.36 Outage and incident announcements; 18.32 Closure, holiday and emergency-banner announcements; 18.9 Structured intake with validation and conditional questions; 12.14 Multiple languages.
- **Systems to connect:** Property-management software later.
- **Special rules:** Emergency priority rules; tenant-privacy rules.

### Legal practices [H]
- **Typical calls:** new-matter enquiries, consultations, case status, document requests, urgent deadlines.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.4 New vs existing customer branching; 18.23 Matter intake with conflict-check data; 18.9 Structured intake with validation and conditional questions; 18.10 Lead qualification and scoring, routed to the right person; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.18 Caller acting on behalf of someone else (authorized-person rules); 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.41 Recording pause during sensitive capture; 3.8 PII masking in logs and model input; 18.39 Presence-aware transfer (only to staff who are available); 18.47 Send a form or link after the call (notification only); 18.31 VIP and priority-caller routing.
- **Systems to connect:** Google Calendar; practice-management tools later.
- **Special rules:** Confidentiality; no legal advice; conflict-check data; privilege cautions.

### Insurance agencies [E]
- **Typical calls:** quotes, policy changes, certificates, claims first notice, billing, renewals.
- **Capabilities beyond the core pack:** 18.21 Claim or incident first-notice intake; 18.22 Policy and account service requests (certificates, address changes); 18.10 Lead qualification and scoring, routed to the right person; 18.11 Quote or estimate request with callback scheduling; 18.9 Structured intake with validation and conditional questions; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.18 Caller acting on behalf of someone else (authorized-person rules); 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 11.3 Billing questions; 11.4 Take a payment by phone; 17.2 Booking with writeback (availability, book, move, cancel); 17.21 Speed-to-lead outbound; 18.47 Send a form or link after the call (notification only); 18.45 Consent-based offer and upsell flows; 3.7 Step-up verification for sensitive actions; 18.4 New vs existing customer branching; 18.2 Multi-location: per-location hours, numbers and routing.
- **Systems to connect:** Google Calendar; agency-management systems later.
- **Special rules:** Licensing and disclosure rules; no coverage promises; state-specific rules.

### Tax, accounting and financial advisory [E]
- **Typical calls:** consultation booking, document requests, deadlines, status questions, onboarding.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.4 New vs existing customer branching; 18.9 Structured intake with validation and conditional questions; 18.10 Lead qualification and scoring, routed to the right person; 18.47 Send a form or link after the call (notification only); 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.41 Recording pause during sensitive capture; 3.8 PII masking in logs and model input; 18.32 Closure, holiday and emergency-banner announcements; 18.29 Caller history recognition (welcome back, last visit); 17.22 Reminders, no-show follow-up, reactivation (outbound).
- **Systems to connect:** Google Calendar; practice tools later.
- **Special rules:** No tax or financial advice; seasonal peaks; data-security rules.

### Mortgage and lending [E]
- **Typical calls:** new-lead qualification, application status, document requests, rate questions, callbacks.
- **Capabilities beyond the core pack:** 17.21 Speed-to-lead outbound; 18.10 Lead qualification and scoring, routed to the right person; 18.9 Structured intake with validation and conditional questions; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 18.17 Consent capture logged with timestamp (treatment, marketing, recording); 18.47 Send a form or link after the call (notification only); 18.29 Caller history recognition (welcome back, last visit); 17.2 Booking with writeback (availability, book, move, cancel); 1.16 Callback request; 18.31 VIP and priority-caller routing; 18.42 Opt-out and do-not-call capture; 3.8 PII masking in logs and model input.
- **Systems to connect:** CRM and loan-origination tools later.
- **Special rules:** Lending and disclosure regulations; no rate promises; consent for contact.

### Banks and credit unions [H]
- **Typical calls:** balance questions, card issues, branch hours, disputes, fraud reports.
- **Capabilities beyond the core pack:** 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 3.7 Step-up verification for sensitive actions; 18.7 Emergency and urgent triage with immediate escalation; 18.30 Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers; 3.8 PII masking in logs and model input; 18.41 Recording pause during sensitive capture; 18.2 Multi-location: per-location hours, numbers and routing; 18.32 Closure, holiday and emergency-banner announcements; 1.14 Warm transfer with spoken summary; 18.39 Presence-aware transfer (only to staff who are available); 12.14 Multiple languages.
- **Systems to connect:** Core banking is high-risk; start with branch information and escalation.
- **Special rules:** Strict security and regulation; never move money without strong verification.

### Restaurants [E]
- **Typical calls:** reservations, takeout orders, hours, menu and allergy questions, catering enquiries.
- **Capabilities beyond the core pack:** 18.24 Reservation with party size, special requests and dietary notes; 18.25 Takeout or delivery order with menu modifiers; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.34 Class, event and tour registration; 18.5 Waitlist and cancellation backfill; 18.32 Closure, holiday and emergency-banner announcements; 18.2 Multi-location: per-location hours, numbers and routing; 18.29 Caller history recognition (welcome back, last visit); 18.45 Consent-based offer and upsell flows; 18.10 Lead qualification and scoring, routed to the right person; 11.7 Order / ticket / case status; 18.33 Post-call survey by voice.
- **Systems to connect:** Google Calendar for reservations; OpenTable, Toast, Square later.
- **Special rules:** Allergy information must be accurate or escalated to staff.

### Hotels, travel and venues [E]
- **Typical calls:** room and event bookings, availability, amenities, changes, group enquiries.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.24 Reservation with party size, special requests and dietary notes; 18.34 Class, event and tour registration; 18.10 Lead qualification and scoring, routed to the right person; 18.11 Quote or estimate request with callback scheduling; 18.5 Waitlist and cancellation backfill; 18.31 VIP and priority-caller routing; 18.2 Multi-location: per-location hours, numbers and routing; 12.14 Multiple languages; 18.29 Caller history recognition (welcome back, last visit); 18.47 Send a form or link after the call (notification only); 18.35 Membership and subscription changes; 11.7 Order / ticket / case status.
- **Systems to connect:** Property-management and booking systems later.
- **Special rules:** Cancellation-policy accuracy; multilingual guests.

### Auto repair and dealerships [E]
- **Typical calls:** service scheduling, status, quotes, parts, sales enquiries, tow requests.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.28 Vehicle service scheduling with plate or VIN lookup; 18.11 Quote or estimate request with callback scheduling; 18.10 Lead qualification and scoring, routed to the right person; 18.37 Arrival-window notifications (outbound); 11.7 Order / ticket / case status; 18.29 Caller history recognition (welcome back, last visit); 18.7 Emergency and urgent triage with immediate escalation; 18.2 Multi-location: per-location hours, numbers and routing; 17.21 Speed-to-lead outbound; 18.45 Consent-based offer and upsell flows.
- **Systems to connect:** Google Calendar; shop-management systems later.
- **Special rules:** Quote accuracy; safety-related escalation.

### Retail, e-commerce and distribution [E]
- **Typical calls:** order status, returns, product questions, account and invoice questions, wholesale orders.
- **Capabilities beyond the core pack:** 18.13 Order status lookup (read-only, verified); 18.14 Returns, refunds and exchanges initiation; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 11.7 Order / ticket / case status; 11.3 Billing questions; 11.4 Take a payment by phone; 18.15 Secure payment: masked capture or pay-by-link notification; 18.10 Lead qualification and scoring, routed to the right person; 18.35 Membership and subscription changes; 18.43 Branching troubleshooting scripts for any product; 18.2 Multi-location: per-location hours, numbers and routing; 18.45 Consent-based offer and upsell flows; 18.29 Caller history recognition (welcome back, last visit).
- **Systems to connect:** Order systems and CRMs via API.
- **Special rules:** Read-only order access first; verification before disclosing data.

### Salons, spas, fitness and studios [H]
- **Typical calls:** bookings, class sign-up, memberships, cancellations, pricing.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.1 Book with a specific provider, technician, room or resource; 18.3 Service catalog: durations, prices, prerequisites, who can perform; 18.5 Waitlist and cancellation backfill; 18.6 Recurring appointments and series; 18.34 Class, event and tour registration; 18.35 Membership and subscription changes; 18.46 Appointment-prep instructions read out after booking; 18.2 Multi-location: per-location hours, numbers and routing; 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.29 Caller history recognition (welcome back, last visit); 18.45 Consent-based offer and upsell flows.
- **Systems to connect:** Google Calendar; booking platforms later.
- **Special rules:** Cancellation and no-show policies.

### Education, childcare and schools [H]
- **Typical calls:** enrollment enquiries, tours, absences, schedules, fees, closures.
- **Capabilities beyond the core pack:** 18.34 Class, event and tour registration; 18.9 Structured intake with validation and conditional questions; 18.32 Closure, holiday and emergency-banner announcements; 18.18 Caller acting on behalf of someone else (authorized-person rules); 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.2 Multi-location: per-location hours, numbers and routing; 12.14 Multiple languages; 18.7 Emergency and urgent triage with immediate escalation; 17.22 Reminders, no-show follow-up, reactivation (outbound); 18.36 Outage and incident announcements; 18.47 Send a form or link after the call (notification only).
- **Systems to connect:** Student-information systems later.
- **Special rules:** Minor-data protection; verify guardians; emergency procedures.

### Telecom, ISP and utilities [E]
- **Typical calls:** outages, troubleshooting, billing, plan changes, technician visits, routing to support tiers.
- **Capabilities beyond the core pack:** 11.1 Outage / service-status check; 11.2 Guided troubleshooting; 18.43 Branching troubleshooting scripts for any product; 11.3 Billing questions; 11.4 Take a payment by phone; 11.9 Plan and package information; 11.7 Order / ticket / case status; 11.8 Open a ticket or case; 17.2 Booking with writeback (availability, book, move, cancel); 18.36 Outage and incident announcements; 18.37 Arrival-window notifications (outbound); 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 3.7 Step-up verification for sensitive actions; 18.45 Consent-based offer and upsell flows; 18.31 VIP and priority-caller routing; 1.14 Warm transfer with spoken summary; 2.2 DTMF input; 12.14 Multiple languages; 18.2 Multi-location: per-location hours, numbers and routing.
- **Systems to connect:** Existing routing flow in this repo; billing and OSS systems via API.
- **Special rules:** Customer-data verification; consent-based offers; outage accuracy.

### Logistics, delivery and trucking [H]
- **Typical calls:** shipment status, delivery windows, rescheduling, driver contact, claims.
- **Capabilities beyond the core pack:** 18.13 Order status lookup (read-only, verified); 11.7 Order / ticket / case status; 17.2 Booking with writeback (availability, book, move, cancel); 18.37 Arrival-window notifications (outbound); 18.21 Claim or incident first-notice intake; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 18.36 Outage and incident announcements; 18.2 Multi-location: per-location hours, numbers and routing; 1.14 Warm transfer with spoken summary.
- **Systems to connect:** Tracking and dispatch APIs later.
- **Special rules:** Accurate status only; no delivery promises not in the system.

### Nonprofits, faith organisations and government [H]
- **Typical calls:** hours, events, donations, service requests, permits, closures, multilingual enquiries.
- **Capabilities beyond the core pack:** 18.34 Class, event and tour registration; 18.15 Secure payment: masked capture or pay-by-link notification; 18.32 Closure, holiday and emergency-banner announcements; 11.8 Open a ticket or case; 11.7 Order / ticket / case status; 12.14 Multiple languages; 18.47 Send a form or link after the call (notification only); 18.33 Post-call survey by voice; 18.2 Multi-location: per-location hours, numbers and routing; 18.36 Outage and incident announcements.
- **Systems to connect:** Event and case systems later.
- **Special rules:** Public-service accessibility; language access; records rules.

### IT support, MSPs and B2B software [H]
- **Typical calls:** ticket creation, status, outage reports, password resets (escalate), sales enquiries.
- **Capabilities beyond the core pack:** 11.8 Open a ticket or case; 11.7 Order / ticket / case status; 18.43 Branching troubleshooting scripts for any product; 18.7 Emergency and urgent triage with immediate escalation; 18.16 Verification variants: date of birth, last 4, PIN, one-time code; 3.7 Step-up verification for sensitive actions; 18.10 Lead qualification and scoring, routed to the right person; 17.21 Speed-to-lead outbound; 18.36 Outage and incident announcements; 18.39 Presence-aware transfer (only to staff who are available); 18.12 Dispatch: on-call paging and job creation in field-service software; 17.2 Booking with writeback (availability, book, move, cancel).
- **Systems to connect:** Ticketing and CRM via API.
- **Special rules:** Never reset credentials by voice without strong verification.

### Staffing and recruiting [H]
- **Typical calls:** candidate screening, interview scheduling, client requests, status questions.
- **Capabilities beyond the core pack:** 17.2 Booking with writeback (availability, book, move, cancel); 18.9 Structured intake with validation and conditional questions; 18.10 Lead qualification and scoring, routed to the right person; 17.21 Speed-to-lead outbound; 17.22 Reminders, no-show follow-up, reactivation (outbound); 12.14 Multiple languages; 18.5 Waitlist and cancellation backfill; 18.29 Caller history recognition (welcome back, last visit); 18.31 VIP and priority-caller routing; 18.42 Opt-out and do-not-call capture.
- **Systems to connect:** Applicant-tracking systems later.
- **Special rules:** Fair-hiring rules; consent for contact.

## 3. Reuse: build these first

Industries using each capability, most shared first (core pack excluded). This ordering sets the build priority.

| Rank | ID | Capability | Industries | Tier |
|---|---|---|---|---|
| 1 | 17.2 | Booking with writeback (availability, book, move, cancel) | 20 of 26 | M |
| 2 | 18.2 | Multi-location: per-location hours, numbers and routing | 18 of 26 | M |
| 3 | 18.16 | Verification variants: date of birth, last 4, PIN, one-time code | 15 of 26 | M |
| 4 | 18.29 | Caller history recognition (welcome back, last visit) | 14 of 26 | M |
| 5 | 18.10 | Lead qualification and scoring, routed to the right person | 14 of 26 | M |
| 6 | 18.1 | Book with a specific provider, technician, room or resource | 11 of 26 | M |
| 7 | 17.22 | Reminders, no-show follow-up, reactivation (outbound) | 11 of 26 | M |
| 8 | 18.7 | Emergency and urgent triage with immediate escalation | 10 of 26 | M |
| 9 | 18.4 | New vs existing customer branching | 10 of 26 | M |
| 10 | 18.30 | Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers | 10 of 26 | M |
| 11 | 18.9 | Structured intake with validation and conditional questions | 9 of 26 | M |
| 12 | 18.45 | Consent-based offer and upsell flows | 9 of 26 | M |
| 13 | 18.3 | Service catalog: durations, prices, prerequisites, who can perform | 9 of 26 | M |
| 14 | 18.17 | Consent capture logged with timestamp (treatment, marketing, recording) | 9 of 26 | M |
| 15 | 11.7 | Order / ticket / case status | 9 of 26 | M |
| 16 | 3.8 | PII masking in logs and model input | 8 of 26 | M |
| 17 | 18.5 | Waitlist and cancellation backfill | 8 of 26 | M |
| 18 | 12.14 | Multiple languages | 8 of 26 | M |
| 19 | 18.47 | Send a form or link after the call (notification only) | 7 of 26 | S |
| 20 | 18.36 | Outage and incident announcements | 7 of 26 | S |
| 21 | 18.32 | Closure, holiday and emergency-banner announcements | 7 of 26 | S |
| 22 | 18.31 | VIP and priority-caller routing | 7 of 26 | S |
| 23 | 3.7 | Step-up verification for sensitive actions | 6 of 26 | S |
| 24 | 18.34 | Class, event and tour registration | 6 of 26 | S |
| 25 | 18.18 | Caller acting on behalf of someone else (authorized-person rules) | 6 of 26 | S |
| 26 | 17.21 | Speed-to-lead outbound | 6 of 26 | S |
| 27 | 11.3 | Billing questions | 6 of 26 | S |
| 28 | 18.8 | Emergency-services redirect script, region-aware | 5 of 26 | S |
| 29 | 18.37 | Arrival-window notifications (outbound) | 5 of 26 | S |
| 30 | 18.35 | Membership and subscription changes | 5 of 26 | S |
| 31 | 18.11 | Quote or estimate request with callback scheduling | 5 of 26 | S |
| 32 | 18.46 | Appointment-prep instructions read out after booking | 4 of 26 | S |
| 33 | 18.41 | Recording pause during sensitive capture | 4 of 26 | S |
| 34 | 18.39 | Presence-aware transfer (only to staff who are available) | 4 of 26 | S |
| 35 | 18.12 | Dispatch: on-call paging and job creation in field-service software | 4 of 26 | S |
| 36 | 11.4 | Take a payment by phone | 4 of 26 | S |
| 37 | 18.6 | Recurring appointments and series | 3 of 26 | C |
| 38 | 18.48 | After-hours on-call escalation for true emergencies only | 3 of 26 | C |
| 39 | 18.43 | Branching troubleshooting scripts for any product | 3 of 26 | C |
| 40 | 18.27 | Maintenance request intake with priority rules | 3 of 26 | C |
| 41 | 18.20 | Insurance and plan-acceptance questions, with coverage details captured | 3 of 26 | C |
| 42 | 18.19 | Refill and renewal requests captured without advice | 3 of 26 | C |
| 43 | 18.13 | Order status lookup (read-only, verified) | 3 of 26 | C |
| 44 | 11.8 | Open a ticket or case | 3 of 26 | C |
| 45 | 1.16 | Callback request | 3 of 26 | C |
| 46 | 1.14 | Warm transfer with spoken summary | 3 of 26 | C |
| 47 | 18.42 | Opt-out and do-not-call capture | 2 of 26 | C |
| 48 | 18.33 | Post-call survey by voice | 2 of 26 | C |
| 49 | 18.26 | Property inquiry and showing scheduling | 2 of 26 | C |
| 50 | 18.24 | Reservation with party size, special requests and dietary notes | 2 of 26 | C |
| 51 | 18.21 | Claim or incident first-notice intake | 2 of 26 | C |
| 52 | 18.15 | Secure payment: masked capture or pay-by-link notification | 2 of 26 | C |
| 53 | 2.2 | DTMF input | 1 of 26 | C |
| 54 | 18.28 | Vehicle service scheduling with plate or VIN lookup | 1 of 26 | C |
| 55 | 18.25 | Takeout or delivery order with menu modifiers | 1 of 26 | C |
| 56 | 18.23 | Matter intake with conflict-check data | 1 of 26 | C |
| 57 | 18.22 | Policy and account service requests (certificates, address changes) | 1 of 26 | C |
| 58 | 18.14 | Returns, refunds and exchanges initiation | 1 of 26 | C |
| 59 | 11.9 | Plan and package information | 1 of 26 | C |
| 60 | 11.2 | Guided troubleshooting | 1 of 26 | C |
| 61 | 11.1 | Outage / service-status check | 1 of 26 | C |

Tier rule: core pack = M; used by 8 or more industries = M; 4 to 7 = S; fewer = C.

## 4. First demo (2 weeks): four industry personas

Chosen to cover different capability families: scheduling (dental), emergency triage and dispatch (home services), structured intake and verification (insurance), and routing plus troubleshooting (telecom, the existing flow in this repo).

Together with the core pack they use 55 of 76 capabilities and cover **20 of the 20 most-shared capabilities** (by the ranking above). Not covered: none.

### Two-week scope (rough estimate, one developer)

| Days | Work | Catalog IDs |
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

## Related
[FEATURES](FEATURES.md) · [BUILD_PLAN](../03-plan/BUILD_PLAN.md) · [PROFILES](../04-design/PROFILES.md) (how an industry becomes a profile) · [BUSINESS_NEEDS](../01-business/BUSINESS_NEEDS.md) · [PORTFOLIO_AND_AGENCY_PLAN](../01-business/PORTFOLIO_AND_AGENCY_PLAN.md) · [PRODUCT_INDEX](PRODUCT_INDEX.md)
