---
tags: [decision]
---

# 0005: Use the framework before our own code

**Decision.** Before building a call feature, check what LiveKit Agents already provides in the version we require (`REUSE_MAP.md` section 2A, `BETTER_IMPLEMENTATIONS.md`). Use it when it does the job, and keep our code guards around it. Code written by us stays where the framework has nothing, or where a rule of ours must hold (verification before the model speaks, transfer limits, no phone numbers in logs).

**Why.** The framework is maintained against the speech models we run, is Apache-2.0, and already covers filler speech, ending a call, keypad capture, voicemail detection, evals and a second-model fallback. Our own versions (an English-only goodbye detector, a planned digit accumulator) would have to be kept in step with providers by us, and some are weaker (the goodbye detector cannot work in other languages).

**Cost and limits.**
- Several of these APIs are labelled beta. A new framework release can change them, so pin the version and cover each with a scenario.
- None has run in a call with our four speech models. Each needs a live check before it replaces working code (see the RUNBOOK).
- Using a framework feature never moves a decision to the model. The model may ask to end a call or transfer; code still decides whether it may ([0002](0002-code-decides-the-model-speaks.md)).
- This revises [0004](0004-hold-and-goodbye-are-handled-in-code.md) only for ending a call: the planned `EndCallTool` runs beside our detector and behind our guards, and the detector stays as the English fast path until evals show it is not needed.

## Related
[BETTER_IMPLEMENTATIONS](../../07-research/BETTER_IMPLEMENTATIONS.md) · [REUSE_MAP](../../07-research/REUSE_MAP.md) · [ARCHITECTURE](../ARCHITECTURE.md) · [0002](0002-code-decides-the-model-speaks.md) · [0004](0004-hold-and-goodbye-are-handled-in-code.md) · [DESIGN_INDEX](../DESIGN_INDEX.md)
