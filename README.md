# WhatsApp LiveKit Python Integration

Production-ready Python application integrating WhatsApp Cloud API calls with LiveKit using the native connector approach.

## Features

- 📞 **WhatsApp Call Handling** - Webhook processing for WhatsApp Cloud API call events
- 🤖 **AI Voice Agent** - Natural voice conversations using Deepgram STT + GPT-4o-mini + Cartesia TTS
- 🔊 **Voice Activity Detection** - Silero VAD for natural turn-taking
- 🔇 **Noise Cancellation** - Built-in telephony-grade noise reduction
- ⚡ **Production Ready** - Async architecture with proper error handling

## Architecture

```
WhatsApp Call → Meta Webhook → FastAPI → LiveKit Agent → AI Response
                    ↓
            ConnectorService
                    ↓
            LiveKit Room ← Agent (STT → LLM → TTS)
```

## Prerequisites

- Python 3.10+
- WhatsApp Business API access with calling enabled
- LiveKit Cloud account (or self-hosted LiveKit server)
- API keys for:
  - LiveKit
  - OpenAI
  - Deepgram
  - Cartesia

## Installation

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd whatsapp-livekit-python
   ```

2. **Create virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Download model files**
   ```bash
   python agent.py download-files
   ```

5. **Configure environment**
   ```bash
   cp .env.example .env
   # Edit .env with your API keys
   ```

## Configuration

Create a `.env` file with the following variables:

```bash
# LiveKit Configuration
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your_api_key
LIVEKIT_API_SECRET=your_api_secret

# WhatsApp Configuration
WHATSAPP_PHONE_NUMBER_ID=your_phone_number_id
WHATSAPP_API_KEY=your_whatsapp_business_api_token
WHATSAPP_CLOUD_API_VERSION=23.0

# Meta Webhook
META_VERIFY_TOKEN=your_verify_token

# AI Services
OPENAI_API_KEY=your_openai_key
DEEPGRAM_API_KEY=your_deepgram_key
CARTESIA_API_KEY=your_cartesia_key

# Server
PORT=3000
```

## Usage

### Development Mode

Run both webhook server and agent with hot-reload:

```bash
python main.py dev
```

### Production Mode

```bash
python main.py start
```

### Webhook Server Only

For testing the webhook without the agent:

```bash
python main.py webhook
```

### Agent Only

Run just the AI agent (for debugging):

```bash
python agent.py dev
```

## Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check for monitoring |
| GET | `/webhook` | Meta webhook verification |
| POST | `/webhook` | WhatsApp call event handler |

## Meta Webhook Configuration

1. Go to [Meta Developer Console](https://developers.facebook.com/)
2. Select your WhatsApp Business App
3. Navigate to **Webhooks** settings
4. Add your server URL: `https://your-domain.com/webhook`
5. Set the verify token (must match `META_VERIFY_TOKEN`)
6. Subscribe to the **calls** webhook field

## Call Flow

When a WhatsApp call is received:

```
📨 Webhook event received
📞 Incoming WhatsApp call detected: {callId, from, to}
🔐 SDP Offer received, length: 1033
🤖 Dispatching agent to join room...
✅ Agent connected to LiveKit room
📡 Now accepting WhatsApp call...
✅ Call accepted successfully in 2000ms
👤 WhatsApp caller connected
🔊 Audio track received
🤖 Agent: "Hello! How can I help you today?"
```

## Production Deployment

### Using Gunicorn/Uvicorn

```bash
# Install production server
pip install gunicorn

# Run webhook server
gunicorn webhook:app -w 4 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:3000

# Run agent in separate process
python agent.py start
```

### Docker

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN python agent.py download-files

CMD ["python", "main.py", "start"]
```

### Environment Variables for Production

- Use a secrets manager (AWS Secrets Manager, Google Secret Manager, etc.)
- Never commit `.env` to version control
- Set up proper logging aggregation
- Configure health check monitoring

## Key Differences from Node.js Version

| Node.js | Python |
|---------|--------|
| WebRTC polyfills needed | ✅ Native SDK |
| Reconnection issues | ✅ Stable connections |
| Community support | ✅ Official LiveKit support |
| Callback-based | ✅ async/await with asyncio |
| Manual error handling | ✅ Python try/except |
| Custom audio pipeline | ✅ livekit-agents framework |

## Troubleshooting

### "403 Forbidden: whatsapp call is not enabled"

Contact LiveKit support to enable WhatsApp calling for your project.

### Agent not connecting to room

Ensure the agent is started before accepting calls. The agent must be in the room before `accept_whatsapp_call()` is called.

### No audio from caller

1. Check that SDP exchange completed successfully
2. Verify audio track subscription in logs
3. Ensure noise cancellation is configured correctly

### STT not detecting speech

1. Verify Deepgram API key is valid
2. Check that VAD is detecting voice activity
3. Review audio sample rate compatibility

## License

MIT License

## Support

For issues related to:
- **LiveKit SDK**: [LiveKit GitHub](https://github.com/livekit/python-sdks)
- **WhatsApp API**: [Meta Developer Forums](https://developers.facebook.com/community/)
- **This integration**: Open an issue in this repository
