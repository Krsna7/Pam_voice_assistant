---
tags: [decision]
---

# 0002: Code decides, the model speaks

**Decision.** Verification, transfer permission, business hours, holidays, limits and the "one transfer per call" rule are enforced in code. The model is told the results as facts and is not asked to compute them.

**Why.** A model can be talked out of a rule, can misread a clock, and can call a tool twice. A transfer to a closed team or a second transfer drops the caller. Rules in code are testable offline; rules in a prompt are only measured on live calls.

**Cost.** More code per rule, and the prompt and the code must agree. Tests cover the code rules; the prompt's handling of each tool result (for example `unknown_route`, which the prompt does not mention yet) is not fully checked.

## Related
[ARCHITECTURE](../ARCHITECTURE.md) · [PROFILES](../PROFILES.md) · [E2E_TEST_PLAN](../../06-testing/E2E_TEST_PLAN.md) · [0001](0001-profiles-are-yaml-data.md) · [0004](0004-hold-and-goodbye-are-handled-in-code.md) · [DESIGN_INDEX](../DESIGN_INDEX.md)
