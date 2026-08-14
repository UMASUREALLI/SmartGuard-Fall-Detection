# SmartGuard fall-detection MVP

SmartGuard watches one patient through a webcam, detects a rapid downward movement
followed by a sustained horizontal posture, gives the person time to cancel, and
then records and sends a caregiver alert.

> This is a prototype, not a certified medical device or a replacement for direct
> supervision/emergency services. Camera-only systems can miss falls or create
> false alarms. Obtain informed consent, keep video local where possible, and test
> with supervised simulations before relying on it.

## Run it

Python 3.10+ is recommended. The existing `com` virtual environment already has
the main packages installed.

```powershell
Copy-Item config.example.json config.json
.\com\Scripts\python.exe -m smartguard.app
```

The first run downloads the small `yolo11n-pose.pt` pose model. Keep the whole
body visible, mount the camera securely, and use even lighting. Press `Space` to
cancel a suspected-fall alert, or `Q` to quit.

To evaluate a recorded, consented test video instead of a live camera:

```powershell
.\com\Scripts\python.exe -m smartguard.app --source .\test-video.mp4
```

## Notify a caregiver

Every confirmed event is written to `data/alerts.jsonl`. For a real remote alert,
choose one of these environment configurations before starting the app.

Telegram (simple and recommended for this prototype):

1. Open `@BotFather` in Telegram, create a bot with `/newbot`, and copy its token.
2. Ask the relative to open the new bot and press **Start**. A bot cannot initiate
   a private conversation until the recipient has contacted it.
3. In PowerShell, set the token, retrieve the chat ID, then start SmartGuard:

```powershell
$env:TELEGRAM_BOT_TOKEN = "123456789:your_bot_token"
$updates = Invoke-RestMethod "https://api.telegram.org/bot$env:TELEGRAM_BOT_TOKEN/getUpdates"
$env:TELEGRAM_CHAT_ID = [string]$updates.result[-1].message.chat.id
.\com\Scripts\python.exe -m smartguard.app
```

With `save_snapshot` enabled, Telegram receives the fall image and alert caption.
Set it to `false` in `config.json` if a text-only alert is preferred. Keep the bot
token private—it controls the bot.

Generic webhook (recommended for an n8n/Zapier/Make/custom workflow):

```powershell
$env:SMARTGUARD_WEBHOOK_URL = "https://your-private-endpoint.example/fall"
```

Twilio SMS:

```powershell
$env:TWILIO_ACCOUNT_SID = "..."
$env:TWILIO_AUTH_TOKEN = "..."
$env:TWILIO_FROM_NUMBER = "+1..."
$env:CAREGIVER_PHONE = "+91..."
```

Never commit credentials. For deployment, the notification service should retry,
escalate to a second contact when unacknowledged, and expose delivery status.

## Detection flow

1. Select the largest visible person and estimate their pose.
2. Measure downward speed using body height, so camera resolution matters less.
3. Require a horizontal bounding box or torso after the rapid movement.
4. Confirm the posture for 1.5 seconds.
5. Show a 10-second cancellation countdown, then send the alert once.

Tune thresholds in `config.json` only after collecting representative, consented
test clips for standing, sitting quickly, bending, lying down, and simulated falls.

## Tests

```powershell
.\com\Scripts\python.exe -m unittest discover -s tests -v
```

The tests cover a real fall sequence, an already-lying person, a recovered
stumble, and cancellation. A production version should add multi-camera/device
health checks, encrypted storage, caregiver acknowledgement, an emergency button,
and evaluation against a diverse fall/non-fall dataset.
