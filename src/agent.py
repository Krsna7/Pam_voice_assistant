"""
Unified LiveKit voice agent: one codebase, several speech models.

    MODEL_PROVIDER=openai       -> OpenAI Realtime   (OPENAI_REALTIME_MODEL, e.g. gpt-realtime-2.1)
    MODEL_PROVIDER=openai-live  -> OpenAI GPT-Live   (GPT_LIVE_MODEL, e.g. gpt-live-1)
    MODEL_PROVIDER=gemini       -> Gemini Live       (GEMINI_MODEL, e.g. gemini-3.8-live, gemini-4-live)
    MODEL_PROVIDER=nova         -> Amazon Nova Sonic (NOVA_VERSION=2 or 2.5)

Run:  python src/agent.py start     (or `dev` / `console`)

Call flow: wait for the caller, check their caller ID in code, then start the model with the result
and have it say the Row 1 line. call_control.CallController handles silence, the call-length limit
and model failures.
"""
import json
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from livekit import agents, rtc
from livekit.agents import Agent, AgentSession, JobContext, room_io

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))  # the connectors/ package

import business_profile  # noqa: E402
import callers  # noqa: E402
import extras  # noqa: E402
import observability  # noqa: E402
import security  # noqa: E402
import stepup  # noqa: E402
import tools  # noqa: E402
import tools_ext  # noqa: E402
import tracing  # noqa: E402
from business_profile import BusinessProfile  # noqa: E402
from call_control import CallController, silence_timeout  # noqa: E402
from prompt import build_instructions, opening_instructions  # noqa: E402
from tools import CallState  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
for env_file in (".env", ".env.local"):
    load_dotenv(ROOT / env_file)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("phone-assistant")


def _flag(name: str, default: str = "true") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


PROVIDERS = ("openai", "openai-live", "gemini", "nova")


def provider() -> str:
    value = os.getenv("MODEL_PROVIDER", "openai").strip().lower()
    if value not in PROVIDERS:
        raise RuntimeError(f"MODEL_PROVIDER must be one of {PROVIDERS}, got {value!r}")
    return value


def _voice(state: CallState | None, field: str, env: str, default: str) -> str:
    """Voice for this provider: the business profile's choice, else the environment, else the default."""
    profile = getattr(state, "profile", None)
    chosen = getattr(profile.voice, field, "") if profile is not None else ""
    return chosen or os.getenv(env, default)


def turn_options(name: str, state: CallState | None) -> dict:
    """Extra model arguments for how fast the caller's turn ends, from the profile (empty means provider default)."""
    turns = getattr(getattr(state, "profile", None), "turns", None)
    if turns is None:
        return {}
    if name == "openai" and turns.openai_eagerness:
        from openai.types.realtime.realtime_audio_input_turn_detection import SemanticVad

        return {"turn_detection": SemanticVad(
            type="semantic_vad", eagerness=turns.openai_eagerness, create_response=True, interrupt_response=True)}
    if name == "gemini" and (turns.gemini_start_sensitivity or turns.gemini_end_sensitivity or turns.gemini_silence_ms):
        from google.genai import types

        detection = {}
        if turns.gemini_start_sensitivity:
            detection["start_of_speech_sensitivity"] = getattr(
                types.StartSensitivity, f"START_SENSITIVITY_{turns.gemini_start_sensitivity.upper()}")
        if turns.gemini_end_sensitivity:
            detection["end_of_speech_sensitivity"] = getattr(
                types.EndSensitivity, f"END_SENSITIVITY_{turns.gemini_end_sensitivity.upper()}")
        if turns.gemini_silence_ms:
            detection["silence_duration_ms"] = turns.gemini_silence_ms
        return {"realtime_input_config": types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(**detection))}
    return {}


def _make_llm(name: str, userdata: CallState | None = None):
    """The speech model for one provider."""
    if name == "openai":  # OpenAI Realtime, e.g. gpt-realtime-2.1
        from livekit.plugins import openai

        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        return openai.realtime.RealtimeModel(
            model=os.getenv("OPENAI_REALTIME_MODEL", "gpt-realtime-2.1"),
            voice=_voice(userdata, "openai_voice", "OPENAI_VOICE", "alloy"),
            modalities=["audio"],
            api_key=key,
            **turn_options("openai", userdata),
        )

    if name == "openai-live":  # OpenAI GPT-Live full-duplex, e.g. gpt-live-1
        from livekit.plugins import openai

        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        return openai.realtime.GPTLiveModel(
            model=os.getenv("GPT_LIVE_MODEL", "gpt-live-1"),
            voice=_voice(userdata, "gpt_live_voice", "GPT_LIVE_VOICE", "marin"),
            api_key=key,
        )

    if name == "gemini":  # Gemini Live, e.g. gemini-3.8-live / gemini-4-live
        from livekit.plugins import google

        return google.realtime.RealtimeModel(
            model=os.getenv("GEMINI_MODEL", "gemini-3.8-live"),
            voice=_voice(userdata, "gemini_voice", "GEMINI_VOICE", "Puck"),
            api_key=os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or None,
            **turn_options("gemini", userdata),
        )

    # Amazon Nova Sonic via Bedrock
    from livekit.plugins import aws

    if not (os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY")):
        logger.warning("AWS keys not in env; relying on the default AWS credential chain")
    factory = {
        "2": aws.realtime.RealtimeModel.with_nova_sonic_2,
        "2.5": aws.realtime.RealtimeModel.with_nova_sonic_2_5,
    }.get(os.getenv("NOVA_VERSION", "2.5").strip())
    if factory is None:
        raise RuntimeError("NOVA_VERSION must be '2' or '2.5'")
    return factory(
        voice=_voice(userdata, "nova_voice", "NOVA_VOICE_ID", "tiffany"),
        turn_detection=(
            getattr(getattr(getattr(userdata, "profile", None), "turns", None), "nova_turn_detection", "")
            or os.getenv("NOVA_TURN_DETECTION", "MEDIUM")
        ).upper(),
        generate_reply_timeout=float(os.getenv("NOVA_GENERATE_REPLY_TIMEOUT", "20")),
    )


def fallback_provider(primary: str) -> str:
    """The second speech model to fall back to (feature 1.13), from FALLBACK_PROVIDER; "" for none."""
    value = os.getenv("FALLBACK_PROVIDER", "").strip().lower()
    if not value or value == primary:
        return ""
    if value not in PROVIDERS:
        raise RuntimeError(f"FALLBACK_PROVIDER must be one of {PROVIDERS}, got {value!r}")
    return value


def build_llm(name: str, userdata: CallState | None = None):
    """The speech model for this call: the chosen one, behind LiveKit's fallback adapter when a second provider is set.

    The adapter keeps the chat context across a swap. If the two models cannot be combined (it requires matching
    capabilities) or the second cannot be built, the call carries on with the first alone: a fallback must never
    stop the call from starting."""
    primary = _make_llm(name, userdata)
    second = fallback_provider(name)
    if not second:
        return primary
    try:
        from livekit.agents.llm import RealtimeModelFallbackAdapter

        return RealtimeModelFallbackAdapter(
            [primary, _make_llm(second, userdata)], cooldown=float(os.getenv("FALLBACK_COOLDOWN_SECONDS", "30"))
        )
    except Exception as exc:
        logger.warning("[fallback] %s cannot back up %s, continuing without a second model: %s", second, name, exc)
        return primary


def build_session(name: str, userdata: CallState | None = None) -> AgentSession:
    # LiveKit marks the caller "away" after this many quiet seconds; CallController reacts to it.
    common = {"user_away_timeout": silence_timeout(userdata)}
    if userdata is not None:
        common["userdata"] = userdata
        turns = getattr(getattr(userdata, "profile", None), "turns", None)
        if turns is not None:
            common["turn_handling"] = {
                "interruption": {
                    "min_duration": turns.interruption_min_duration_s,
                    "min_words": turns.interruption_min_words,
                    # keep what the caller says while the greeting cannot be interrupted
                    "discard_audio_if_uninterruptible": not turns.protect_opening,
                }
            }
    return AgentSession(**common, llm=build_llm(name, userdata))


NOISE_MODELS = ("bvc", "bvc_telephony", "nc", "off")


def noise_model() -> str:
    """Which noise-cancellation model to use. `bvc` is the general voice model (the original default),
    `bvc_telephony` is the model made for phone audio, `nc` is plain noise cancellation."""
    if not _flag("NOISE_CANCELLATION"):
        return "off"
    value = os.getenv("NOISE_MODEL", "bvc").strip().lower()
    if value not in NOISE_MODELS:
        raise RuntimeError(f"NOISE_MODEL must be one of {NOISE_MODELS}, got {value!r}")
    return value


def build_room_options(name: str, participant_identity: str | None = None) -> room_io.RoomOptions:
    audio_in = None
    model = noise_model()
    if model != "off":
        try:
            from livekit.plugins import noise_cancellation

            options = {"bvc": noise_cancellation.BVC, "bvc_telephony": noise_cancellation.BVCTelephony,
                       "nc": noise_cancellation.NC}[model]()
            audio_in = room_io.AudioInputOptions(noise_cancellation=options)
            logger.info("noise cancellation: %s", model)
        except Exception as exc:
            logger.warning("noise cancellation unavailable: %s", exc)
    if audio_in is None:
        audio_in = room_io.AudioInputOptions()

    kwargs = {}
    if name == "openai":
        kwargs["audio_output"] = room_io.AudioOutputOptions(sample_rate=8000, num_channels=1)
    if _flag("SIP_ONLY"):
        kwargs["participant_kinds"] = [rtc.ParticipantKind.PARTICIPANT_KIND_SIP]
    if participant_identity:
        # talk to the participant whose caller ID was checked
        kwargs["participant_identity"] = participant_identity

    return room_io.RoomOptions(
        audio_input=audio_in,
        text_output=False,
        close_on_disconnect=True,
        **kwargs,
    )


class CallRoutingAgent(Agent):
    def __init__(self, verified: bool = False, profile: BusinessProfile | None = None, status=None, vip: bool = False,
                 memory: str = "") -> None:
        profile = profile or business_profile.registry().default()
        super().__init__(
            instructions=build_instructions(verified, profile, status, vip=vip, memory=memory),
            tools=list(tools.tools_for(profile)) + list(tools_ext.ext_tools_for(profile)),
        )


_SPAM_FILTERS: dict[str, security.SpamFilter] = {}


def spam_filter(profile: BusinessProfile) -> security.SpamFilter:
    """One filter per business for the life of the worker, so the per-hour limit counts across calls."""
    f = _SPAM_FILTERS.get(profile.id)
    if f is None:
        env = [n for n in os.getenv(profile.spam.numbers_env, "").split(",")] if profile.spam.numbers_env else []
        f = _SPAM_FILTERS[profile.id] = security.SpamFilter(
            [*profile.spam.numbers, *env], profile.spam.prefixes, profile.spam.max_calls_per_hour)
    return f


def prepare_call(state: CallState, profile: BusinessProfile, caller) -> str:
    """Per-call setup that needs the caller's number, done in code before the model exists.

    Returns "" to carry on, or the reason the call is not for the assistant: "spam" or "rollout"."""
    numbers = [n for n in (tools.normalize_phone_number(x) for x in tools.caller_numbers(caller)) if n]
    if numbers:
        state.caller_e164 = numbers[0]
        state.caller_key = security.caller_key(numbers[0])
    why = spam_filter(profile).blocked(state.caller_e164)
    if why:
        logger.info("[entrypoint] call blocked: %s", why)  # never the number
        return "spam"
    if observability.rollout_decision(profile, state.room) == "person":
        return "rollout"
    return ""


def memory_brief(state: CallState, profile: BusinessProfile) -> str:
    if not profile.memory.enabled:
        return ""
    entry = callers.recall(state.tenant_id, state.caller_e164, profile.memory.retention_days)
    state.memory_entry = entry
    return callers.brief(entry, greet_by_name=profile.memory.greet_by_name)


def attach_actions(state: CallState, profile: BusinessProfile) -> None:
    """The action layer and step-up check for this call. A broken connector setting must not stop the call."""
    try:
        vault = None
        if os.getenv("TOKEN_VAULT_KEY"):
            vault = security.TokenVault()
        state.layer = extras.build_layer(state, profile, vault=vault)
        if profile.actions.step_up != "none":
            conns = state.layer.connectors
            state.stepup = stepup.StepUp(state, profile.actions.step_up, contacts=conns.contacts, sms=conns.sms,
                                         pin_env=profile.actions.pin_env)
    except Exception as exc:
        logger.error("[entrypoint] actions unavailable: %s", type(exc).__name__)
        state.layer = None


def pick_profile(caller) -> tuple[BusinessProfile, bool]:
    """The business this call is for, chosen by the number the caller dialed."""
    return business_profile.registry().resolve(tools.dialed_number(caller))


def job_metadata(ctx) -> dict:
    try:
        meta = json.loads(getattr(getattr(ctx, "job", None), "metadata", "") or "{}")
        return meta if isinstance(meta, dict) else {}
    except ValueError:
        return {}


async def entrypoint(ctx: JobContext) -> None:
    room = getattr(ctx.room, "name", "<unknown>")
    tracing.setup()  # no-op unless TRACING=on
    if job_metadata(ctx).get("outbound"):  # an outbound campaign call (Phase 7)
        import outbound_call

        await outbound_call.run(ctx, job_metadata(ctx))
        return
    model = provider()
    state = CallState(provider=model, room=room)
    logger.info("[entrypoint] room=%s provider=%s", room, model)

    kinds = [rtc.ParticipantKind.PARTICIPANT_KIND_SIP] if _flag("SIP_ONLY") else None
    caller = await (ctx.wait_for_participant(kind=kinds) if kinds else ctx.wait_for_participant())

    # Which business is this? Chosen in code from the dialed number, before the model exists.
    profile = status = None
    try:
        profile, matched = pick_profile(caller)
        status = profile.status()
        state.profile, state.tenant_id = profile, profile.tenant_id
        state.verification_required = profile.verification.required
        state.max_attempts = profile.limits.max_phone_attempts
        state.open_reason = status.reason
        state.vip = tools.is_vip(profile, caller)
        logger.info("[entrypoint] profile=%s matched_by_number=%s open=%s vip=%s", profile.id, matched, status.open, state.vip)
    except Exception:
        logger.exception("[entrypoint] could not load a business profile room=%s", room)

    memory = ""
    controller_early = CallController(None, ctx, state)
    if profile is not None:
        reason = prepare_call(state, profile, caller)
        if reason == "spam":
            state.end_reason = "spam_blocked"
            ctx.add_shutdown_callback(controller_early.finish)
            await controller_early.hang_up("spam_blocked")
            return
        if reason == "rollout":
            state.shadow = True
            route = profile.shadow.route or profile.fallback_route
            ctx.add_shutdown_callback(controller_early.finish)
            if route:
                await tools._transfer(None, route, state=state, source="rollout", reason="other", summary="Staged rollout: a person takes this call")
            else:
                logger.error("[entrypoint] rollout sent the call to a person but no route is set")
            return
        attach_actions(state, profile)
        memory = memory_brief(state, profile)

    # Verification runs in code, before the model can say anything.
    if state.verification_required:
        state.caller_id_present, state.verified = await tools.verify_caller_id(
            caller, tools._registry_file(state)
        )
        if state.verified:
            state.verified_by = "caller_id"
    logger.info(
        "[entrypoint] caller_id_present=%s verified=%s", state.caller_id_present, state.verified
    )

    controller = controller_early
    ctx.add_shutdown_callback(controller.finish)
    try:
        if profile is None:
            raise RuntimeError("no business profile")
        session = build_session(model, userdata=state)
        controller.session = session
        controller.attach()
        controller.attach_room(ctx.room)
        await session.start(
            room=ctx.room,
            agent=CallRoutingAgent(verified=state.verified, profile=profile, status=status, vip=state.vip, memory=memory),
            room_options=build_room_options(model, participant_identity=caller.identity),
        )
        controller.start()
        session.generate_reply(
            instructions=opening_instructions(state.verified, profile, status),
            tool_choice="none",
            # the greeting (disclosure, consent) must be heard in full
            allow_interruptions=not profile.turns.protect_opening,
        )
    except Exception:
        logger.exception("[entrypoint] could not start the speech session room=%s", room)
        # Nobody can talk to the caller: hand them to a person instead of leaving dead air.
        await controller.fallback("model_start_failed")


if __name__ == "__main__":
    provider()  # fail fast on a bad MODEL_PROVIDER
    business_profile.registry().default()  # fail fast on a bad profile or DEFAULT_PROFILE
    tools.check_registry_source()
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
            # one agent name per provider so dispatch rules can A/B different phone numbers
            agent_name=os.getenv("AGENT_NAME") or f"call-routing-{provider()}",
            port=int(os.getenv("LIVEKIT_AGENT_PORT", "8082")),
        )
    )
