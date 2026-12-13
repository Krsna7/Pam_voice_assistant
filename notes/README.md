---
tags: [hub]
---

# Project notes: the single source of truth

**New here? Read [00-START_HERE](00-START_HERE.md) first**: a 20-minute walk-through and a guide to reading this folder.

Everything about this project is written down here: what it is, what we plan to build, what is built, how it works, how to run it, and why it is built this way. If it is not in `notes/`, it is not decided. Open this folder as an Obsidian vault (File → Open folder as vault), or read it in VS Code.

**What the project is.** A business voice assistant on LiveKit Agents (Python). It answers phone calls, verifies the caller in code, and handles the call from a per-business profile. Today it routes calls (the original telecom IVR) and runs a second demo business; it is being built out in phases into a configurable assistant for many industries, sold as an agency product. Voice only for now; US first.

## Structure
```
notes/
  00-START_HERE.md              walk-through and how to read this folder
  README.md                     this hub
  01-business/                  who buys it and how it is sold
  02-product/                   features and industry packs
  03-plan/                      build plan and progress record
  04-design/                    architecture, profiles
    decisions/                  one short page per hard-to-reverse choice
  05-operations/                run, test, debug
  06-testing/                   live-call test plan and caller scenarios
  07-research/                  open-source reuse map, landscape, better implementations
  tools/                        plan.py regenerates BUILD_PLAN; check_links.py
```
Each folder has an index page: [business](01-business/BUSINESS_INDEX.md) · [product](02-product/PRODUCT_INDEX.md) · [plan](03-plan/PLAN_INDEX.md) · [design](04-design/DESIGN_INDEX.md) · [operations](05-operations/OPERATIONS_INDEX.md) · [testing](06-testing/TESTING_INDEX.md) · [research](07-research/RESEARCH_INDEX.md). A new page goes in the folder that matches its question, is listed in that folder's index, and gets a Related line. A new decision starts from [the template](04-design/decisions/0000-template.md).

## Where things stand
Phases 0 and 1 are built and pass the offline tests (239). Nothing has been run on a live phone call or a real model provider yet. Phase 2 (keypad, routing and handoff) is next. Details: [PROGRESS](03-plan/PROGRESS.md).

## Map

| Question | Read |
|---|---|
| What is built, and how well is it verified? | [PROGRESS](03-plan/PROGRESS.md) |
| How does a call flow through the code, and who decides what? | [ARCHITECTURE](04-design/ARCHITECTURE.md) |
| How do I add or change a business? | [PROFILES](04-design/PROFILES.md) |
| How do I run it, test it, read a call summary, debug a call? | [RUNBOOK](05-operations/RUNBOOK.md) |
| Why was it built this way? | [0001 profiles are YAML](04-design/decisions/0001-profiles-are-yaml-data.md), [0002 code decides](04-design/decisions/0002-code-decides-the-model-speaks.md), [0003 E.164 numbers](04-design/decisions/0003-phone-numbers-are-e164.md), [0004 hold and goodbye](04-design/decisions/0004-hold-and-goodbye-are-handled-in-code.md), [0005 framework first](04-design/decisions/0005-use-the-framework-before-our-own-code.md), [0006 keypad and escalation](04-design/decisions/0006-keypad-and-escalation-are-decided-in-code.md) |
| What features exist or are planned (about 300, with IDs)? | [FEATURES](02-product/FEATURES.md) |
| In what order, and what must be true before the next phase? | [BUILD_PLAN](03-plan/BUILD_PLAN.md) |
| What does each industry need? | [INDUSTRY_CATALOG](02-product/INDUSTRY_CATALOG.md) |
| What do businesses actually ask for? | [BUSINESS_NEEDS](01-business/BUSINESS_NEEDS.md) |
| How do we sell it and set up the agency? | [PORTFOLIO_AND_AGENCY_PLAN](01-business/PORTFOLIO_AND_AGENCY_PLAN.md) |
| What can we reuse from open source, and under what licence? | [REUSE_MAP](07-research/REUSE_MAP.md) |
| What do the open-source projects look like? | [OPEN_SOURCE_LANDSCAPE](07-research/OPEN_SOURCE_LANDSCAPE.md) |
| How do real callers behave, and does the plan cope? | [CONVERSATION_SCENARIOS](06-testing/CONVERSATION_SCENARIOS.md) |
| What must we test on live calls, and where can it break? | [E2E_TEST_PLAN](06-testing/E2E_TEST_PLAN.md) |

Outside this folder: `../README.md` (the project front page), `../TELEPHONY.md` (Twilio and Telnyx setup), `../TODO.md` (older task list, superseded by BUILD_PLAN), `../env.example` (every setting).

## Suggested reading order
The full walk-through, with paths by purpose, is in [00-START_HERE](00-START_HERE.md).

1. This page and [PROGRESS](03-plan/PROGRESS.md).
2. [ARCHITECTURE](04-design/ARCHITECTURE.md), then [PROFILES](04-design/PROFILES.md).
3. [BUILD_PLAN](03-plan/BUILD_PLAN.md) for what comes next, [FEATURES](02-product/FEATURES.md) when you need a feature's details.
4. [REUSE_MAP](07-research/REUSE_MAP.md) before building anything, so we do not rebuild what exists.

## Using it in Obsidian
- **Graph view:** Cmd+G (Ctrl+G). Every page links to this hub and to its neighbours through its Related section, so the graph shows how the notes connect. In the graph's Groups tab, add one group per tag to colour the nodes: `tag:#plan`, `tag:#research`, `tag:#design`, `tag:#build-record`, `tag:#testing`, `tag:#decision`, `tag:#how-to`.
- **Diagrams:** Mermaid diagrams are in [ARCHITECTURE](04-design/ARCHITECTURE.md) (six), [PROFILES](04-design/PROFILES.md) (two), [PROGRESS](03-plan/PROGRESS.md) (two), [RUNBOOK](05-operations/RUNBOOK.md) (one) and [BUILD_PLAN](03-plan/BUILD_PLAN.md) (two).
- **Tags:** each page starts with a small `tags:` block (shown as Properties). Click a tag in the tag pane to list the pages.
- **Outline:** the Outline pane lists the headings of the open page, which helps in the long ones.

## Rules for keeping this current
1. A feature's row in `FEATURES.md` and its entry in `PROGRESS.md` change in the same commit as the code.
2. `PROGRESS.md` says what was **verified** and how (offline test, or a live call), and what was **not**. Never write "works" for something only a live call can show.
3. Use the feature ID (for example `1.19`) in the doc, the commit message and the test name.
4. A choice that is hard to reverse gets a short page in `decisions/`.
5. No real phone numbers, keys or customer data in any page.
6. Every page ends with a Related line and is listed in its folder's index; add the links when you add a page, or the new page will float alone in the graph.
7. `BUILD_PLAN.md` is generated: edit a feature's status, name, tier or source in `FEATURES.md`, and the phase data (assignment, exit gates, notes) in `tools/plan.py`, then run `python3 notes/tools/plan.py --write`. Never edit `BUILD_PLAN.md` by hand. See [tools](tools/README.md).

## Known gaps in these notes
- `INDUSTRY_CATALOG.md` and `CONVERSATION_SCENARIOS.md` were generated once and are hand-maintained now; the old generators are archived in `tools/archive/` and must not be rerun.
- Estimates in the agency plan are rough guesses, not measurements.
- Research notes record what was read at the time (December 2026); pricing and licences should be rechecked before relying on them.
