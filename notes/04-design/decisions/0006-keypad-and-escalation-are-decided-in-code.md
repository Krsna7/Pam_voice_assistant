---
tags: [decision]
---

# 0006: Keypad digits and escalation are decided in code

**Decision.** A keypad digit is read by code, not by the model. While a business still has to verify the caller (and `keypad.number_entry` is on) digits are a phone number, collected until `#` or a quiet spell and checked like a spoken number; otherwise a digit is a menu key that goes through the same router as a spoken request. Escalation to a person (asked for one, angry, confused twice in a row, a sensitive phrase) is also detected in code, and the transfer goes through the same checks, including verification and opening hours.

**Why.** Rule 2: code decides, the model speaks. A model cannot be trusted to count confused turns or to refuse a keypress from an unverified caller. An angry caller must not be able to skip verification, so the escalation waits for it and then connects.

**Cost and limits.**
- The framework's `GetDtmfTask` was not used: it is beta and runs through the model. Revisit after live tests (see [0005](0005-use-the-framework-before-our-own-code.md): a framework feature is used when it can sit behind our guards).
- The phrase lists are English only and short on purpose; they err toward doing nothing. A wrong flag sends a caller to a person, a missed flag leaves the model to handle it as before.
- Nothing has been tested with a real keypad event or a real carrier. A digit typed while the model is speaking, and a carrier that sends each digit twice, are the first things to check live.

## Related
[ARCHITECTURE](../ARCHITECTURE.md) · [PROFILES](../PROFILES.md) · [0002](0002-code-decides-the-model-speaks.md) · [0005](0005-use-the-framework-before-our-own-code.md) · [DESIGN_INDEX](../DESIGN_INDEX.md)
