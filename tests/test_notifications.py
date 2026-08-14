import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from smartguard.notifications import Alert, CaregiverNotifier


class TelegramNotificationTests(unittest.TestCase):
    def alert(self, snapshot_path=""):
        return Alert(
            patient_name="Test patient",
            location="Test room",
            detected_at="2026-08-13T12:00:00+05:30",
            message="Possible fall detected",
            snapshot_path=snapshot_path,
        )

    @patch.dict(
        os.environ,
        {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_CHAT_ID": "12345"},
        clear=True,
    )
    @patch("smartguard.notifications.requests.post")
    def test_sends_telegram_text_alert(self, post):
        post.return_value = Mock()
        with tempfile.TemporaryDirectory() as directory:
            notifier = CaregiverNotifier(Path(directory) / "alerts.jsonl")
            channels = notifier.send(self.alert())

        self.assertIn("Telegram", channels)
        self.assertTrue(post.call_args.args[0].endswith("/sendMessage"))
        self.assertEqual(post.call_args.kwargs["json"]["chat_id"], "12345")
        post.return_value.raise_for_status.assert_called_once()

    @patch.dict(
        os.environ,
        {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_CHAT_ID": "12345"},
        clear=True,
    )
    @patch("smartguard.notifications.requests.post")
    def test_sends_snapshot_as_telegram_photo(self, post):
        post.return_value = Mock()
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "fall.jpg"
            snapshot.write_bytes(b"test-image")
            notifier = CaregiverNotifier(Path(directory) / "alerts.jsonl")
            channels = notifier.send(self.alert(str(snapshot)))

        self.assertIn("Telegram", channels)
        self.assertTrue(post.call_args.args[0].endswith("/sendPhoto"))
        self.assertIn("photo", post.call_args.kwargs["files"])
        post.return_value.raise_for_status.assert_called_once()


if __name__ == "__main__":
    unittest.main()
