---
tags: [tools]
---

# Tools for the notes

| File | What it does | Safe to rerun? |
|---|---|---|
| `plan.py` | Regenerates [BUILD_PLAN](../03-plan/BUILD_PLAN.md) from the status, name and tier of each row in [FEATURES](../02-product/FEATURES.md) plus the phase data inside the script (order, exit gates, notes, status lines, which feature belongs to which phase). Run `python3 notes/tools/plan.py` for a dry run and add `--write` to overwrite. | Yes. It reproduces the current page exactly |
| `check_links.py` | Fails if any relative link between pages is broken | Yes |
| `archive/` | One-time scripts that first created the industry catalog, the portal and conversation-craft sections of FEATURES, the scenarios page and the folder structure | **No.** They append to or rewrite pages that were edited by hand later. They refuse to run without `--force` |

## How to change the plan
1. **Status, name, tier or source of a feature:** edit its row in `FEATURES.md` (hand-maintained). Update `PROGRESS.md` when something is built.
2. **Which phase a feature is in, exit gates, build notes, phase status lines:** edit the data in `plan.py`, then run it with `--write`. Do not edit `BUILD_PLAN.md` by hand; the next run would undo it.
3. **New feature:** add its row to `FEATURES.md`, add its id to a phase in `plan.py`, run the script (it warns about a feature that is not in any phase), and update the counts table at the end of `FEATURES.md`.
4. `INDUSTRY_CATALOG.md` and `CONVERSATION_SCENARIOS.md` are hand-maintained now; their old generators are in `archive/`.

## Related
[Project notes hub](../README.md) · [BUILD_PLAN](../03-plan/BUILD_PLAN.md) · [FEATURES](../02-product/FEATURES.md)
