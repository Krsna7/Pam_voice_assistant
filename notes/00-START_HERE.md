---
tags: [hub, guide]
---

# Start here: a walk-through and how to read this folder

This folder is the project's single source of truth. This page tells you what is in it, in what order to read it, and how to read the symbols and codes you will meet. The one-page summary and the map by question are in the [hub](README.md).

## The project in one minute
A business voice assistant. A customer phones a business; a LiveKit worker answers; code works out which business was dialed, who the caller is and whether the business is open; a speech model then talks to the caller while code enforces the rules that must not fail (verification, transfers, hours, limits). Each business is a YAML profile, so a new client is data, not code. Built in phases, sold as an agency product, voice only for now, US first.

## A 20-minute tour
Read these in order. Stop after any step if you only need the picture.

| Step | Read | You learn | Time |
|---|---|---|---|
| 1 | [Hub](README.md) | What exists and where | 3 min |
| 2 | [PROGRESS](03-plan/PROGRESS.md) | What is built, what is verified, what is not | 5 min |
| 3 | [ARCHITECTURE](04-design/ARCHITECTURE.md) | How one call flows; the diagrams do most of the work | 6 min |
| 4 | [PROFILES](04-design/PROFILES.md) | How a business is described | 4 min |
| 5 | [BUILD_PLAN](03-plan/BUILD_PLAN.md), the phase summary and Phase 2 only | What comes next | 2 min |

## Reading paths by purpose

| If you want to... | Read, in order |
|---|---|
| Know where the project stands | [PROGRESS](03-plan/PROGRESS.md) → [BUILD_PLAN](03-plan/BUILD_PLAN.md) |
| Add a new client or industry | [INDUSTRY_CATALOG](02-product/INDUSTRY_CATALOG.md) → [PROFILES](04-design/PROFILES.md) → `profiles/demo_dental.yaml` |
| Build the next feature | [BUILD_PLAN](03-plan/BUILD_PLAN.md) (the phase) → [FEATURES](02-product/FEATURES.md) (the row) → [REUSE_MAP](07-research/REUSE_MAP.md) (is it already available?) → [ARCHITECTURE](04-design/ARCHITECTURE.md) |
| Fix or debug a call | [RUNBOOK](05-operations/RUNBOOK.md) → [ARCHITECTURE](04-design/ARCHITECTURE.md) |
| Test properly before a client demo | [E2E_TEST_PLAN](06-testing/E2E_TEST_PLAN.md) → [CONVERSATION_SCENARIOS](06-testing/CONVERSATION_SCENARIOS.md) |
| Pitch or price the service | [BUSINESS_NEEDS](01-business/BUSINESS_NEEDS.md) → [PORTFOLIO_AND_AGENCY_PLAN](01-business/PORTFOLIO_AND_AGENCY_PLAN.md) |
| Understand why a choice was made | [decisions](04-design/DESIGN_INDEX.md) |
| Check what open source offers, and its licence | [REUSE_MAP](07-research/REUSE_MAP.md) → [OPEN_SOURCE_LANDSCAPE](07-research/OPEN_SOURCE_LANDSCAPE.md) |

## How the folders are organised
The numbers give the order a newcomer should think in: why → what → when → how → run → check → background.

| Folder | Question it answers | Index |
|---|---|---|
| `01-business/` | Who buys it and how is it sold? | [BUSINESS_INDEX](01-business/BUSINESS_INDEX.md) |
| `02-product/` | What does it do? | [PRODUCT_INDEX](02-product/PRODUCT_INDEX.md) |
| `03-plan/` | In what order, and how far along are we? | [PLAN_INDEX](03-plan/PLAN_INDEX.md) |
| `04-design/` | How is it built, and why? | [DESIGN_INDEX](04-design/DESIGN_INDEX.md) |
| `05-operations/` | How do I run and debug it? | [OPERATIONS_INDEX](05-operations/OPERATIONS_INDEX.md) |
| `06-testing/` | How do we know it works? | [TESTING_INDEX](06-testing/TESTING_INDEX.md) |
| `07-research/` | What already exists elsewhere? | [RESEARCH_INDEX](07-research/RESEARCH_INDEX.md) |

## How to read a page

**Symbols and codes**

| You see | It means | Where |
|---|---|---|
| ✅ ◐ ❌ | Built, partly built, not started. These columns can be out of date; [PROGRESS](03-plan/PROGRESS.md) is the current record | FEATURES, BUILD_PLAN |
| **M** / **S** / **C** | Tier: must-have for launch / should-have / could-have later | FEATURES, BUILD_PLAN |
| `17.2`, `1.19`, `20.2` | Feature ID: section number, then item. The same ID is used in commits, tests and docs | everywhere |
| Phase 0 to 11, U0 to U5 | Build phases; U is the portal and UI track that runs alongside | BUILD_PLAN |
| Exit gate | What must be true before a phase counts as done | BUILD_PLAN |
| **E** / **H** | Industry evidence: **E** seen in real postings or data, **H** a hypothesis to confirm with a client | INDUSTRY_CATALOG |
| Adapt / Pattern / Idea / Test | How to reuse a reference project's work: copy and change it, follow its design, take only the idea, or reuse its tests | REUSE_MAP |
| **R** / **L** | The reference file was read / only located | REUSE_MAP |
| AGPL | A licence that forbids copying code into our project. Ideas only | REUSE_MAP, CLAUDE.md |
| K1 to K10 | Known failure points in the live-call plan; K10 is the "hold on" hang-up, now fixed in code | E2E_TEST_PLAN |
| RW-1 to RW-28 | Real-world test additions from the senior-QA review | E2E_TEST_PLAN |
| Families A to N | Groups of caller scenarios (150 in total) | CONVERSATION_SCENARIOS |
| S-001 and up | Offline scenarios in `evals/scenarios/` | PROGRESS, evals |
| Tags: `#plan` `#design` `#testing` `#research` `#decision` `#how-to` `#build-record` | The kind of page. Click one to list all pages of that kind | every page |

**Words used throughout**

| Term | Meaning |
|---|---|
| Profile | One YAML file that describes one business: numbers, greeting, hours, teams, flow, limits |
| Tenant | One client business. Its data and settings stay separate from others |
| Route / transfer target | A team a call can be sent to (for example `front_desk`), with its own number and hours |
| Fallback route | Where a call goes if the speech model fails or the call runs too long |
| Verified | The caller's number matched the business's registry, checked in code before the model speaks |
| Code decides, the model speaks | Rules that must not fail are enforced in code; the model only phrases things. See [decision 0002](04-design/decisions/0002-code-decides-the-model-speaks.md) |
| Offline test | Runs with fakes: no phone, no model, no keys. Proves the code rules, not how a real call sounds |
| Live call | A real phone call through a carrier and a real model. Nothing is verified to this level yet |

## How far to trust each page

| Page type | Trust it for | Be careful about |
|---|---|---|
| [PROGRESS](03-plan/PROGRESS.md), [ARCHITECTURE](04-design/ARCHITECTURE.md), [PROFILES](04-design/PROFILES.md), decisions | What the code does today. Kept in step with the code and checked by tests | "Verified" means offline only |
| [FEATURES](02-product/FEATURES.md), [BUILD_PLAN](03-plan/BUILD_PLAN.md) | The list and order of work | Status columns lag behind PROGRESS |
| [E2E_TEST_PLAN](06-testing/E2E_TEST_PLAN.md), [CONVERSATION_SCENARIOS](06-testing/CONVERSATION_SCENARIOS.md) | What to test; a checklist | Most of it has not been run. The "before" verdicts in the scenarios file are judgments |
| [BUSINESS_NEEDS](01-business/BUSINESS_NEEDS.md), [INDUSTRY_CATALOG](02-product/INDUSTRY_CATALOG.md), agency plan | Direction and ideas | Industries tagged H are guesses; estimates are rough, not measured |
| [REUSE_MAP](07-research/REUSE_MAP.md), [OPEN_SOURCE_LANDSCAPE](07-research/OPEN_SOURCE_LANDSCAPE.md) | Where to look and which licence applies | Read in December 2026; recheck versions, licences and prices before relying on them. Some repos were only located, not read |

## Using Obsidian
- Open this `notes/` folder as the vault (File → Open folder as vault).
- **Graph view:** Cmd+G (Ctrl+G). Colour it with one group per tag.
- **Search:** Cmd+Shift+F searches every page; use a feature ID such as `1.19` to find everything about it.
- **Back and forward** between pages: Cmd+Option+Left and Right. The backlinks pane shows who links to the open page.
- **Outline pane:** headings of the open page, useful in the long ones.
- Diagrams are Mermaid. If one does not render, update Obsidian or read it in VS Code's Markdown preview.

## Keeping it up to date
The rules are in the [hub](README.md#rules-for-keeping-this-current). In short: change the code, the feature's row and the [PROGRESS](03-plan/PROGRESS.md) entry together, and say what was verified and how.

## Related
[Hub](README.md) · [PROGRESS](03-plan/PROGRESS.md) · [ARCHITECTURE](04-design/ARCHITECTURE.md) · [BUILD_PLAN](03-plan/BUILD_PLAN.md)
