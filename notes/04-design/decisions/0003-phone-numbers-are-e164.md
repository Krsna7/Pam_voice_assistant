---
tags: [decision]
---

# 0003: Phone numbers are compared in E.164

**Decision.** Every number (caller ID, spoken, registry, profile) is normalised to `+<country><number>` before comparison. A leading `+` or `00` is taken as given; otherwise `DEFAULT_COUNTRY_CODE` (default 1) is assumed. North American rules apply to `+1` only.

**Why.** The first version kept 10 digits, so `+44 2125550101` could match the US number `212-555-0101`, and the first launch markets after the US include the UK, EU and Middle East. A bug of that kind was found in the caller-ID reader while making this change.

**Cost.** The normaliser is a small hand-written rule, not a full library. It checks length and North American shape, not that a number is assigned. Move to a phone-number library if a market needs exact validation. The same function exists in `src/tools.py` and `backend/main.py`; a test checks they agree.

## Related
[ARCHITECTURE](../ARCHITECTURE.md) · [PROGRESS](../../03-plan/PROGRESS.md) (Phase 0, 1.11) · [RUNBOOK](../../05-operations/RUNBOOK.md) · [DESIGN_INDEX](../DESIGN_INDEX.md)
