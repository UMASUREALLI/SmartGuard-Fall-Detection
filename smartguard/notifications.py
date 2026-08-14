"""Caregiver notification channels and a local audit trail."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List

import requests


@dataclass(frozen=True)
class Alert:
    patient_name: str
    location: str
    detected_at: str
    message: str
    snapshot_path: str = ""


class CaregiverNotifier:
    """Send an alert through configured channels.

    SMARTGUARD_WEBHOOK_URL accepts a JSON POST (use an automation service or
    your own server). Telegram and Twilio are enabled when their corresponding
    environment variables are set.
    """

    def __init__(self, audit_path: Path = Path("data/alerts.jsonl")) -> None:
        self.audit_path = audit_path

    @staticmethod
    def has_remote_channel() -> bool:
        if os.getenv("SMARTGUARD_WEBHOOK_URL", "").strip():
            return True
        if all(
            os.getenv(key, "").strip()
            for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
        ):
            return True
        twilio_keys = (
            "TWILIO_ACCOUNT_SID",
            "TWILIO_AUTH_TOKEN",
            "TWILIO_FROM_NUMBER",
            "CAREGIVER_PHONE",
        )
        return all(os.getenv(key, "").strip() for key in twilio_keys)

    def send(self, alert: Alert) -> List[str]:
        self._write_audit(alert)
        results = ["local audit log"]

        webhook = os.getenv("SMARTGUARD_WEBHOOK_URL", "").strip()
        if webhook:
            response = requests.post(webhook, json=asdict(alert), timeout=10)
            response.raise_for_status()
            results.append("caregiver webhook")

        telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        telegram_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if telegram_token and telegram_chat:
            api = f"https://api.telegram.org/bot{telegram_token}"
            snapshot = Path(alert.snapshot_path) if alert.snapshot_path else None
            if snapshot and snapshot.is_file():
                with snapshot.open("rb") as photo:
                    response = requests.post(
                        f"{api}/sendPhoto",
                        data={"chat_id": telegram_chat, "caption": alert.message[:1024]},
                        files={"photo": photo},
                        timeout=20,
                    )
            else:
                response = requests.post(
                    f"{api}/sendMessage",
                    json={"chat_id": telegram_chat, "text": alert.message},
                    timeout=10,
                )
            response.raise_for_status()
            results.append("Telegram")

        sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        from_number = os.getenv("TWILIO_FROM_NUMBER", "").strip()
        to_number = os.getenv("CAREGIVER_PHONE", "").strip()
        if all((sid, token, from_number, to_number)):
            endpoint = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
            response = requests.post(
                endpoint,
                auth=(sid, token),
                data={"From": from_number, "To": to_number, "Body": alert.message},
                timeout=10,
            )
            response.raise_for_status()
            results.append("Twilio SMS")

        return results

    def _write_audit(self, alert: Alert) -> None:
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(asdict(alert), ensure_ascii=False) + "\n")


def build_alert(patient_name: str, location: str, snapshot_path: str = "") -> Alert:
    detected_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    message = (
        f"SmartGuard detected a possible fall for {patient_name} at {location} "
        f"on {detected_at}. Please check on them now. If they are unresponsive, "
        "contact local emergency services."
    )
    return Alert(patient_name, location, detected_at, message, snapshot_path)
