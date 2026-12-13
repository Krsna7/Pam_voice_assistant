"""Mint a browser test token that also dispatches the agent into the room.

The worker registers with an explicit agent name (call-routing-<provider>), and an explicit
agent name turns off automatic dispatch: a browser joining a plain room gets no agent. So the
token asks for the agent itself. LiveKit applies a token's room config only when that join
creates the room, so each run uses a fresh room name by default.

Usage: python src/generate_token.py [room] [participant] [agent_name]
Run the worker with SIP_ONLY=false, or it ignores browser participants.
"""
import os
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv
from livekit import api

ROOT = Path(__file__).resolve().parent.parent
for env_file in (".env", ".env.local"):
    load_dotenv(ROOT / env_file)


def default_agent_name() -> str:
    """Same name the worker registers with in src/agent.py."""
    provider = os.getenv("MODEL_PROVIDER", "openai").strip().lower()
    return os.getenv("AGENT_NAME") or f"call-routing-{provider}"


def generate_token(room: str | None = None, participant: str = "user", agent_name: str | None = None) -> str:
    room = room or f"test-{uuid.uuid4().hex[:8]}"
    agent_name = agent_name or default_agent_name()
    token = (
        api.AccessToken(api_key=os.getenv("LIVEKIT_API_KEY"), api_secret=os.getenv("LIVEKIT_API_SECRET"))
        .with_identity(participant)
        .with_name(participant)
        .with_grants(api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True))
        .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=agent_name)]))
    )
    jwt = token.to_jwt()

    print("=" * 70)
    print(f"Room: {room}")
    print(f"Participant: {participant}")
    print(f"Agent: {agent_name}")
    url = os.getenv("LIVEKIT_URL", "")
    print(f"LiveKit URL: {url or '(LIVEKIT_URL is not set)'}")
    if url:
        print(f"Open once to prefill it: http://localhost:5500/test_client.html?url={url}")
    print(f"\nToken:\n{jwt}\n")
    print("=" * 70)

    return jwt


if __name__ == "__main__":
    room = sys.argv[1] if len(sys.argv) > 1 else None
    participant = sys.argv[2] if len(sys.argv) > 2 else "user"
    agent_name = sys.argv[3] if len(sys.argv) > 3 else None
    generate_token(room, participant, agent_name)
