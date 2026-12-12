import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)
# dummy credentials: nothing here ever reaches a real service
os.environ.update(
    OPENAI_API_KEY="test", GOOGLE_API_KEY="test", AWS_ACCESS_KEY_ID="test",
    AWS_SECRET_ACCESS_KEY="test", AWS_DEFAULT_REGION="us-east-1",
    LIVEKIT_URL="wss://example.livekit.cloud", LIVEKIT_API_KEY="k", LIVEKIT_API_SECRET="s" * 32,
)
for k in ("API_BASE_URL", "MODEL_PROVIDER", "REGISTERED_PHONE_NUMBERS"):
    os.environ.pop(k, None)
