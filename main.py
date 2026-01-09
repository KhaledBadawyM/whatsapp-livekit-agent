"""
WhatsApp LiveKit Python Integration
====================================
Main entry point that runs both the webhook server and AI agent.

This monolithic application handles:
1. Webhook processing for WhatsApp call events (FastAPI)
2. AI agent for voice conversations (LiveKit Agents)

Usage:
    python main.py dev    # Development mode
    python main.py start  # Production mode
"""

import os
import sys
import signal
import asyncio
import logging
import threading
from contextlib import asynccontextmanager

import uvicorn
from dotenv import load_dotenv
from livekit import agents

# Import our modules
from webhook import app as webhook_app
from agent import create_agent_server

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(name)s - %(message)s'
)
logger = logging.getLogger(__name__)


class WebhookServer:
    """
    Manages the FastAPI webhook server in a background thread.
    """
    
    def __init__(self, host: str = "0.0.0.0", port: int = 3000):
        self.host = host
        self.port = port
        self.server = None
        self.thread = None
        self._shutdown_event = threading.Event()
    
    def start(self):
        """Start the webhook server in a background thread."""
        self.thread = threading.Thread(target=self._run_server, daemon=True)
        self.thread.start()
        logger.info(f"🌐 Webhook server started on http://{self.host}:{self.port}")
    
    def _run_server(self):
        """Run the uvicorn server."""
        config = uvicorn.Config(
            webhook_app,
            host=self.host,
            port=self.port,
            log_level="info",
            access_log=True
        )
        self.server = uvicorn.Server(config)
        
        # Run the server
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self.server.serve())
    
    def stop(self):
        """Stop the webhook server."""
        if self.server:
            self.server.should_exit = True
        logger.info("🛑 Webhook server stopped")


def print_banner():
    """Print startup banner with configuration info."""
    port = int(os.getenv("PORT", "3000"))
    livekit_url = os.getenv("LIVEKIT_URL", "not configured")
    
    banner = f"""
╔══════════════════════════════════════════════════════════════╗
║          WhatsApp LiveKit Python Integration                 ║
╠══════════════════════════════════════════════════════════════╣
║  🌐 Webhook Server:  http://0.0.0.0:{port:<5}                  ║
║  🔗 LiveKit URL:     {livekit_url[:40]:<40} ║
║  📞 Endpoints:                                               ║
║      GET  /health   - Health check                           ║
║      GET  /webhook  - Meta verification                      ║
║      POST /webhook  - WhatsApp call events                   ║
╚══════════════════════════════════════════════════════════════╝
"""
    print(banner)


def validate_environment():
    """Validate that all required environment variables are set."""
    required_vars = [
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_API_KEY",
        "META_VERIFY_TOKEN",
        "OPENAI_API_KEY",
        "DEEPGRAM_API_KEY",
    ]
    
    missing = []
    for var in required_vars:
        if not os.getenv(var):
            missing.append(var)
    
    if missing:
        logger.error(f"❌ Missing required environment variables: {', '.join(missing)}")
        logger.error("Please copy .env.example to .env and configure all variables")
        return False
    
    logger.info("✅ Environment configuration validated")
    return True


def run_combined_server():
    """
    Run both webhook server and agent in the same process.
    
    The webhook server runs in a background thread while the
    agent runs in the main thread using LiveKit's CLI.
    """
    print_banner()
    
    # Validate environment (warn but don't exit for dev/testing)
    validate_environment()
    
    # Start webhook server in background
    port = int(os.getenv("PORT", "3000"))
    webhook_server = WebhookServer(port=port)
    webhook_server.start()
    
    # Register signal handlers for graceful shutdown
    def signal_handler(signum, frame):
        logger.info("\n🛑 Shutdown signal received...")
        webhook_server.stop()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Run the agent using LiveKit's CLI
    # This handles the agent server lifecycle
    logger.info("🤖 Starting LiveKit Agent...")
    
    try:
        # Get the original sys.argv
        original_argv = sys.argv.copy()
        
        # If no mode specified, use 'dev' mode
        if len(original_argv) < 2 or original_argv[1] not in ['dev', 'start', 'console']:
            sys.argv = [original_argv[0], 'dev']
        
        agents.cli.run_app(create_agent_server())
    except KeyboardInterrupt:
        logger.info("👋 Shutting down gracefully...")
    finally:
        webhook_server.stop()


def run_webhook_only():
    """Run only the webhook server (for testing/development)."""
    print_banner()
    
    port = int(os.getenv("PORT", "3000"))
    logger.info(f"🌐 Starting webhook server on port {port}")
    
    uvicorn.run(
        "webhook:app",
        host="0.0.0.0",
        port=port,
        reload=True  # Enable hot reload for development
    )


if __name__ == "__main__":
    # Check command line arguments
    if len(sys.argv) > 1 and sys.argv[1] == "webhook":
        # Run only the webhook server
        run_webhook_only()
    else:
        # Run both webhook server and agent
        run_combined_server()
