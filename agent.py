"""
WhatsApp LiveKit AI Agent
=========================
Voice AI agent using LiveKit Agents framework with STT, LLM, and TTS pipeline.
"""

import os
import asyncio
import logging
from dotenv import load_dotenv

from livekit import agents, rtc
from livekit.agents import AgentSession, Agent, room_io
from livekit.plugins import openai, deepgram, cartesia, silero, noise_cancellation
from livekit.plugins.turn_detector.multilingual import MultilingualModel

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class WhatsAppAssistant(Agent):
    """
    Voice AI Assistant for WhatsApp calls.
    
    This agent handles voice conversations with WhatsApp callers,
    using a pipeline of STT → LLM → TTS for natural conversation.
    """
    
    def __init__(self) -> None:
        super().__init__(
            instructions="""You are a helpful voice AI assistant answering WhatsApp calls.
            
You are friendly, professional, and helpful. Keep your responses concise and natural 
since this is a voice conversation. Avoid using complex formatting, punctuation symbols, 
emojis, or special characters that don't work well in spoken audio.

When the call starts, greet the caller warmly and ask how you can help them today.
Listen carefully to their questions and provide helpful, accurate responses.

Key behaviors:
- Speak naturally as if in a phone conversation
- Keep responses brief and to the point
- Ask clarifying questions if needed
- Be polite and professional at all times
"""
        )
    
    async def on_enter(self) -> None:
        """Called when the agent enters a conversation."""
        logger.info("🤖 Agent entered conversation")
    
    async def on_exit(self) -> None:
        """Called when the agent exits a conversation."""
        logger.info("👋 Agent exited conversation")


async def entrypoint(ctx: agents.JobContext):
    """
    Main entrypoint for the AI agent job.
    
    CRITICAL: The agent must join the room and PUBLISH audio (via TTS greeting)
    BEFORE the WhatsApp call is accepted. LiveKit's WhatsApp connector waits
    for a participant to publish audio before accepting the call.
    
    Args:
        ctx: Job context containing room information
    """
    logger.info(f"🚀 Agent job started for room: {ctx.room.name}")
    
    # Create the agent session with STT, LLM, TTS, and turn detection
    # Note: session.start() will connect to the room internally
    session = AgentSession(
        # Speech-to-Text: Deepgram Nova 2
        stt=deepgram.STT(
            model="nova-2-general",
            language="en",
        ),
        
        # Large Language Model: OpenAI GPT-4o-mini
        llm=openai.LLM(
            model="gpt-4o-mini",
            temperature=0.7,
        ),
        
        # Text-to-Speech: Cartesia Sonic
        tts=cartesia.TTS(
            model="sonic-english",
            voice="79a125e8-cd45-4c13-8a67-188112f4dd22",  # Professional female voice
        ),
        
        # Voice Activity Detection: Silero VAD
        vad=silero.VAD.load(),
        
        # Turn detection for natural conversation flow
        turn_detection=MultilingualModel(),
    )
    
    # Configure room options with noise cancellation for telephony
    # CRITICAL: Include CONNECTOR participant kind for WhatsApp calls
    room_options = room_io.RoomOptions(
        audio_input=room_io.AudioInputOptions(
            noise_cancellation=noise_cancellation.BVCTelephony(),
        ),
        participant_kinds=[
            rtc.ParticipantKind.PARTICIPANT_KIND_SIP,
            rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD,
            rtc.ParticipantKind.PARTICIPANT_KIND_CONNECTOR,  # WhatsApp connector
        ],
    )
    
    # Start the agent session - this will publish audio tracks
    logger.info("🎙️ Starting voice pipeline...")
    await session.start(
        room=ctx.room,
        agent=WhatsAppAssistant(),
        room_options=room_options,
    )
    
    # Wait for WhatsApp participant to connect before greeting
    logger.info("⏳ Waiting for WhatsApp caller to connect...")
    
    # Event to signal when WhatsApp participant connects
    caller_connected = asyncio.Event()
    caller_identity = None
    
    @ctx.room.on("participant_connected")
    def on_participant_connected(participant: rtc.RemoteParticipant):
        nonlocal caller_identity
        # Check if this is not the agent itself
        if participant.identity != ctx.room.local_participant.identity and not participant.identity.startswith("agent-"):
            logger.info(f"👤 WhatsApp caller connected: {participant.identity}")
            caller_identity = participant.identity
            caller_connected.set()
    
    @ctx.room.on("track_subscribed")
    def on_track_subscribed(
        track: rtc.Track,
        publication: rtc.TrackPublication,
        participant: rtc.RemoteParticipant
    ):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            logger.info(f"🔊 Audio track received from: {participant.identity}")
    
    # Wait for caller to connect (with timeout)
    try:
        await asyncio.wait_for(caller_connected.wait(), timeout=30.0)
        logger.info(f"✅ Caller {caller_identity} connected, now greeting...")
        
        # NOW generate the greeting - caller is in the room and can hear it
        logger.info("🎤 Generating greeting...")
        await session.generate_reply(
            instructions="Greet the caller warmly. Say: Hello! Thank you for calling. How can I help you today?"
        )
        logger.info("✅ Greeting delivered to caller")
        
    except asyncio.TimeoutError:
        logger.warning("⚠️ Timeout waiting for caller to connect")
    
    # Keep the session running until room is disconnected
    # Use an event to wait for disconnection
    disconnected = asyncio.Event()
    
    @ctx.room.on("disconnected")
    def on_disconnected():
        logger.info("📴 Room disconnected")
        disconnected.set()
    
    # Wait until disconnected
    await disconnected.wait()
    
    # Clean up session
    await session.aclose()
    logger.info("📴 Agent session ended")


# Create the agent server for handling dispatched jobs
def create_agent_server():
    """
    Create and configure the LiveKit agent server.
    
    Returns:
        Configured WorkerOptions for the agent
    """
    return agents.WorkerOptions(
        entrypoint_fnc=entrypoint,
        # Agent will be dispatched to rooms matching this pattern
        # WhatsApp call rooms are named: whatsapp-call-{call_id}
    )


if __name__ == "__main__":
    # Run the agent server using LiveKit's CLI
    logger.info("🤖 Starting WhatsApp AI Agent...")
    agents.cli.run_app(create_agent_server())
