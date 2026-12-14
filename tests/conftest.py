import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))  # the connectors/ package
os.chdir(ROOT)
import tempfile
_STORE = tempfile.mkdtemp(prefix="voice-agent-test-")  # messages and handoff records never touch data/
os.environ["MESSAGES_DIR"] = _STORE + "/messages"
os.environ["HANDOFFS_DIR"] = _STORE + "/handoffs"
for _n in ("AUDIT_DIR", "CALLERS_DIR", "LIMITS_FILE", "CALLS_DIR", "INTAKES_DIR", "BOOKINGS_DIR", "OUTBOUND_DIR"):
    os.environ[_n] = _STORE + "/" + _n.lower()  # nothing a test writes lands in data/
# dummy credentials: nothing here ever reaches a real service
os.environ.update(
    OPENAI_API_KEY="test", GOOGLE_API_KEY="test", AWS_ACCESS_KEY_ID="test",
    AWS_SECRET_ACCESS_KEY="test", AWS_DEFAULT_REGION="us-east-1",
    LIVEKIT_URL="wss://example.livekit.cloud", LIVEKIT_API_KEY="k", LIVEKIT_API_SECRET="s" * 32,
)
# A developer's real .env is loaded when src/agent.py is imported and must not change test results:
# values already in the environment win over .env, so pin the ones the tests depend on.
os.environ.update(DEFAULT_PROFILE="", SIP_ONLY="true", MAX_CALL_SECONDS="600", MODEL_PROVIDER="openai")
for k in ("API_BASE_URL", "REGISTERED_PHONE_NUMBERS"):
    os.environ.pop(k, None)
