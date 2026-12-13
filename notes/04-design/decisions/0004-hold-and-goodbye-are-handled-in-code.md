---
tags: [decision]
---

# 0004: "Hold on" and "bye" are detected in code

**Decision.** The call controller reads final caller transcripts. A short hold phrase pauses the silence timers for `limits.hold_seconds`. A short goodbye ends the call once the assistant has finished speaking, unless the caller talks again first. The prompt also tells the model how to react.

**Why.** Before this, a caller who said "hold on" and went quiet was reprompted, then hung up on. Whether to hang up is a call-control decision and must not depend on the model remembering a prompt rule.

**Cost and limits.** It relies on the provider sending input transcripts. The phrase lists are English only. Detection errs toward doing nothing: it only fires on short utterances, and a longer sentence that merely contains "bye" is ignored. Live calls must confirm it on each provider. **Revised by [0005](0005-use-the-framework-before-our-own-code.md):** for non-English markets the framework's `EndCallTool` will run beside this detector, behind the same guards.

## Related
[ARCHITECTURE](../ARCHITECTURE.md) · [CONVERSATION_SCENARIOS](../../06-testing/CONVERSATION_SCENARIOS.md) · [E2E_TEST_PLAN](../../06-testing/E2E_TEST_PLAN.md) (defect K10) · [0002](0002-code-decides-the-model-speaks.md) · [DESIGN_INDEX](../DESIGN_INDEX.md)
