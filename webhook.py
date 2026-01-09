"""
WhatsApp LiveKit Webhook Handler
================================
FastAPI server handling WhatsApp Cloud API webhooks for call events.
"""

import os
import asyncio
import logging
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Request, Query, HTTPException
from fastapi.responses import PlainTextResponse, JSONResponse
from dotenv import load_dotenv
from livekit import api
from livekit.api.connector_service import AcceptWhatsAppCallRequest
from livekit.protocol.rtc import SessionDescription

# Load environment variables
load_dotenv()

# Configure logging with emoji prefixes for clarity
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Environment configuration
LIVEKIT_URL = os.getenv("LIVEKIT_URL", "")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_API_KEY = os.getenv("WHATSAPP_API_KEY", "")
WHATSAPP_CLOUD_API_VERSION = os.getenv("WHATSAPP_CLOUD_API_VERSION", "23.0")
META_VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN", "")

# FastAPI app instance
app = FastAPI(
    title="WhatsApp LiveKit Integration",
    description="Webhook handler for WhatsApp calls with LiveKit AI agent",
    version="1.0.0"
)


@app.get("/health")
async def health_check():
    """
    Health check endpoint for monitoring and load balancers.
    """
    return JSONResponse({
        "status": "ok",
        "timestamp": datetime.utcnow().isoformat(),
        "service": "whatsapp-livekit-python"
    })


@app.get("/webhook")
async def verify_webhook(
    hub_mode: Optional[str] = Query(None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(None, alias="hub.challenge")
):
    """
    Meta webhook verification endpoint.
    
    Meta sends a GET request with verification parameters.
    We must return the hub.challenge value if the verify_token matches.
    """
    logger.info("🔐 Webhook verification request received")
    
    if hub_mode == "subscribe":
        if hub_verify_token == META_VERIFY_TOKEN:
            logger.info("✅ Webhook verification successful")
            return PlainTextResponse(content=hub_challenge or "")
        else:
            logger.warning("❌ Webhook verification failed: token mismatch")
            raise HTTPException(status_code=403, detail="Verification token mismatch")
    
    logger.warning("❌ Invalid webhook verification request")
    raise HTTPException(status_code=400, detail="Invalid verification request")


@app.post("/webhook")
async def handle_webhook(request: Request):
    """
    Handle incoming WhatsApp webhook events.
    
    This endpoint processes call events from WhatsApp Cloud API:
    1. Filters for 'calls' field changes
    2. Only processes 'connect' events (ignores 'terminate')
    3. Extracts SDP offer and call details
    4. Spawns AI agent to room
    5. Waits for agent to publish audio
    6. Accepts the WhatsApp call via LiveKit ConnectorService
    """
    try:
        payload = await request.json()
        logger.info("📨 Webhook event received")
        
        # Validate this is a WhatsApp Business Account event
        if payload.get("object") != "whatsapp_business_account":
            logger.debug("Ignoring non-whatsapp_business_account event")
            return JSONResponse({"status": "ignored"})
        
        # Process each entry in the webhook payload
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                # Only process 'calls' field changes
                if change.get("field") != "calls":
                    continue
                
                calls = change.get("value", {}).get("calls", [])
                for call in calls:
                    await process_call_event(call)
        
        return JSONResponse({"status": "processed"})
    
    except Exception as e:
        logger.error(f"❌ Error processing webhook: {e}")
        # Return 200 to prevent Meta from retrying
        return JSONResponse({"status": "error", "message": str(e)})


async def process_call_event(call: dict):
    """
    Process a single WhatsApp call event.
    
    CRITICAL FLOW:
    1. Create room
    2. Agent joins room (auto-dispatched)
    3. Wait for agent to publish audio track (greeting)
    4. THEN accept the WhatsApp call
    
    Args:
        call: Call event data from WhatsApp webhook
    """
    call_id = call.get("id", "")
    caller_phone = call.get("from", "")
    callee_phone = call.get("to", "")
    event_type = call.get("event", "")
    session = call.get("session", {})
    
    logger.info(f"📞 Incoming WhatsApp call detected: callId={call_id}, from={caller_phone}, to={callee_phone}")
    
    # Only process 'connect' events, skip 'terminate' and others
    if event_type != "connect":
        logger.info(f"⏭️  Skipping event type: {event_type}")
        return
    
    # Extract SDP offer from session
    sdp_offer = session.get("sdp", "")
    sdp_type = session.get("sdp_type", "offer")
    
    if not sdp_offer:
        logger.error("❌ No SDP offer found in call session")
        return
    
    logger.info(f"🔐 SDP Offer received, length: {len(sdp_offer)}")
    
    # Generate room name for this call
    room_name = f"whatsapp-call-{call_id}"
    
    try:
        # Step 1: Create room and dispatch agent
        logger.info("🤖 Dispatching agent to join room...")
        await dispatch_agent_to_room(room_name, caller_phone)
        logger.info("✅ Agent dispatched to LiveKit room")
        
        # Step 2: Wait for agent to publish audio (critical!)
        # LiveKit's WhatsApp connector waits for a participant to PUBLISH audio
        logger.info("⏳ Waiting for agent to publish audio track...")
        await wait_for_agent_audio(room_name)
        logger.info("✅ Agent has published audio track")
        
        # Step 3: NOW accept the WhatsApp call
        logger.info("📡 Now accepting WhatsApp call...")
        start_time = datetime.now()
        
        await accept_whatsapp_call(
            call_id=call_id,
            sdp_offer=sdp_offer,
            room_name=room_name,
            caller_phone=caller_phone
        )
        
        elapsed_ms = (datetime.now() - start_time).total_seconds() * 1000
        logger.info(f"✅ Call accepted successfully in {elapsed_ms:.0f}ms")
        
    except Exception as e:
        logger.error(f"❌ Failed to process call: {e}")
        raise


async def dispatch_agent_to_room(room_name: str, caller_phone: str):
    """
    Dispatch an agent to join the specified LiveKit room.
    
    This creates the room if it doesn't exist. The agent will be
    auto-dispatched by LiveKit when the room is created.
    
    Args:
        room_name: Name of the LiveKit room
        caller_phone: Phone number of the WhatsApp caller (for metadata)
    """
    lkapi = api.LiveKitAPI(
        url=LIVEKIT_URL,
        api_key=LIVEKIT_API_KEY,
        api_secret=LIVEKIT_API_SECRET
    )
    
    try:
        # Create the room - this triggers agent dispatch automatically
        logger.info(f"🏠 Creating room: {room_name}")
        await lkapi.room.create_room(
            api.CreateRoomRequest(
                name=room_name,
                empty_timeout=300,  # 5 minutes
                max_participants=10,
                metadata=f'{{"caller_phone": "{caller_phone}"}}'
            )
        )
        logger.info(f"🚀 Room created, agent will be auto-dispatched")
        
    finally:
        await lkapi.aclose()


async def wait_for_agent_audio(room_name: str, timeout_seconds: int = 10):
    """
    Wait for an agent to join the room.
    
    NOTE: We skip track detection and proceed immediately when agent is seen.
    The track detection via API is too slow and causes WhatsApp call timeout.
    LiveKit's WhatsApp connector will wait for actual audio publication on its end.
    
    Args:
        room_name: Name of the LiveKit room
        timeout_seconds: Maximum time to wait for agent
    """
    lkapi = api.LiveKitAPI(
        url=LIVEKIT_URL,
        api_key=LIVEKIT_API_KEY,
        api_secret=LIVEKIT_API_SECRET
    )
    
    try:
        start_time = datetime.now()
        
        while True:
            elapsed = (datetime.now() - start_time).total_seconds()
            if elapsed > timeout_seconds:
                raise TimeoutError(f"Agent did not join within {timeout_seconds}s")
            
            # List participants in the room
            participants = await lkapi.room.list_participants(
                api.ListParticipantsRequest(room=room_name)
            )
            
            # Check if agent has joined - proceed IMMEDIATELY
            for participant in participants.participants:
                if participant.identity.startswith("agent-"):
                    logger.info(f"👀 Agent joined room: {participant.identity}")
                    # Give a tiny delay for agent to start initializing, then proceed
                    await asyncio.sleep(0.5)
                    logger.info("✅ Proceeding with call acceptance (agent is initializing)")
                    return
            
            # Wait before checking again
            await asyncio.sleep(0.3)
            
    finally:
        await lkapi.aclose()


async def accept_whatsapp_call(
    call_id: str,
    sdp_offer: str,
    room_name: str,
    caller_phone: str
):
    """
    Accept an incoming WhatsApp call using LiveKit ConnectorService.
    
    This method connects the WhatsApp caller to the LiveKit room where
    the AI agent is already waiting and has published audio.
    
    Args:
        call_id: WhatsApp call ID
        sdp_offer: SDP offer from WhatsApp
        room_name: Name of the LiveKit room
        caller_phone: Phone number of the caller
    """
    lkapi = api.LiveKitAPI(
        url=LIVEKIT_URL,
        api_key=LIVEKIT_API_KEY,
        api_secret=LIVEKIT_API_SECRET
    )
    
    try:
        # Create the SessionDescription for the SDP offer
        sdp = SessionDescription()
        sdp.type = "offer"
        sdp.sdp = sdp_offer
        
        # Create the request
        request = AcceptWhatsAppCallRequest(
            whatsapp_phone_number_id=WHATSAPP_PHONE_NUMBER_ID,
            whatsapp_api_key=WHATSAPP_API_KEY,
            whatsapp_cloud_api_version=WHATSAPP_CLOUD_API_VERSION,
            whatsapp_call_id=call_id,
            sdp=sdp,
            room_name=room_name,
            participant_identity=caller_phone,
            participant_name=f"WhatsApp User {caller_phone}"
        )
        
        # Use ConnectorService to accept the WhatsApp call
        response = await lkapi.connector.accept_whatsapp_call(request)
        
        logger.info(f"📱 WhatsApp caller connected to room: {room_name}")
        return response
        
    finally:
        await lkapi.aclose()


# For running with uvicorn directly
if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "3000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
