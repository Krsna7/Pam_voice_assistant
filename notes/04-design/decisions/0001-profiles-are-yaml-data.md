---
tags: [decision]
---

# 0001: A business is a YAML profile, not code

**Decision.** Everything that differs between businesses (numbers, greeting, hours, targets, flow, wording) is one validated YAML file in `profiles/`, rendered into the prompt. Files first; a database only when the admin portal needs it (Phase 10).

**Why.** Adding a client must not need a code change or a deploy. A schema catches mistakes (an unknown route, a bad time, a duplicate number) at startup instead of on a caller's call. Tenant ids exist from day one because adding them later is expensive.

**Cost.** Editing a profile needs a restart. A free-form prompt is more flexible than rows and rules; `note` and `extra_rules` are the escape hatches.

**Alternatives.** One prompt file per client (no validation, nothing in code can read the hours); a database now (more to build before there is a portal).

## Related
[PROFILES](../PROFILES.md) · [ARCHITECTURE](../ARCHITECTURE.md) · [BUILD_PLAN](../../03-plan/BUILD_PLAN.md) (Phase 1) · [0002](0002-code-decides-the-model-speaks.md) · [DESIGN_INDEX](../DESIGN_INDEX.md)
