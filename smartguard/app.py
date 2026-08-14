"""Webcam application for SmartGuard fall detection."""

from __future__ import annotations

import argparse
import math
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

import cv2

_ultralytics_config_root = Path(__file__).resolve().parent.parent / "data"
(_ultralytics_config_root / "Ultralytics").mkdir(parents=True, exist_ok=True)
os.environ.setdefault(
    "YOLO_CONFIG_DIR", str(_ultralytics_config_root)
)
from ultralytics import YOLO

from .config import Config, load_config
from .detector import DetectionStatus, FallDetector, FallState, PoseObservation
from .notifications import CaregiverNotifier, build_alert


SKELETON = (
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12),
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
)


def _midpoint(a: Tuple[float, float], b: Tuple[float, float]) -> Tuple[float, float]:
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)


def _torso_angle(points, confidences) -> Optional[float]:
    required = (5, 6, 11, 12)
    if any(confidences[index] < 0.35 for index in required):
        return None
    shoulders = _midpoint(points[5], points[6])
    hips = _midpoint(points[11], points[12])
    dx, dy = hips[0] - shoulders[0], hips[1] - shoulders[1]
    return math.degrees(math.atan2(abs(dx), max(abs(dy), 1e-6)))


def _primary_pose(result) -> Tuple[Optional[PoseObservation], object, object]:
    if result.boxes is None or len(result.boxes) == 0 or result.keypoints is None:
        return None, None, None
    boxes = result.boxes.xyxy.cpu().numpy()
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    index = int(areas.argmax())
    x1, y1, x2, y2 = boxes[index]
    width, height = max(x2 - x1, 1.0), max(y2 - y1, 1.0)
    points = result.keypoints.xy[index].cpu().numpy()
    if result.keypoints.conf is None:
        confidences = [1.0] * len(points)
    else:
        confidences = result.keypoints.conf[index].cpu().numpy()
    observation = PoseObservation(
        timestamp=time.monotonic(),
        center_y=float((y1 + y2) / 2.0),
        body_height=float(height),
        box_aspect_ratio=float(width / height),
        torso_angle_from_vertical=_torso_angle(points, confidences),
    )
    return observation, boxes[index], (points, confidences)


def _draw_pose(frame, box, pose) -> None:
    if box is None or pose is None:
        return
    points, confidences = pose
    color = (40, 210, 120)
    x1, y1, x2, y2 = map(int, box)
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
    for start, end in SKELETON:
        if confidences[start] >= 0.35 and confidences[end] >= 0.35:
            a = tuple(map(int, points[start]))
            b = tuple(map(int, points[end]))
            cv2.line(frame, a, b, color, 2)


def _draw_status(frame, status: DetectionStatus, channel_message: str) -> None:
    palette = {
        FallState.MONITORING: (50, 210, 80),
        FallState.VERIFYING: (0, 190, 255),
        FallState.COUNTDOWN: (0, 60, 255),
        FallState.ALERT_SENT: (160, 60, 255),
    }
    color = palette[status.state]
    cv2.rectangle(frame, (0, 0), (frame.shape[1], 92), (20, 24, 30), -1)
    label = status.state.value.replace("_", " ").upper()
    if status.state == FallState.ALERT_SENT:
        if channel_message.startswith("Alert sent:"):
            label = "REMOTE ALERT SENT"
        elif channel_message.startswith("Alert delivery failed:"):
            label = "ALERT DELIVERY FAILED"
        elif channel_message.startswith("NO REMOTE CHANNEL"):
            label = "ALERT SAVED LOCALLY"
        else:
            label = "SENDING CAREGIVER ALERT"
    cv2.putText(frame, f"SmartGuard | {label}", (18, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.75, color, 2)
    detail = "Q: quit"
    if status.state == FallState.COUNTDOWN and status.countdown_remaining is not None:
        detail = f"Possible fall - press SPACE if safe | alert in {status.countdown_remaining:.1f}s"
    elif status.state == FallState.VERIFYING:
        detail = "Checking possible fall..."
    elif status.state == FallState.ALERT_SENT:
        detail = channel_message or "Caregiver alert recorded"
    cv2.putText(frame, detail, (18, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (235, 235, 235), 1)


def _send_alert(notifier, alert, result_holder) -> None:
    try:
        channels = notifier.send(alert)
        if notifier.has_remote_channel():
            result_holder[0] = "Alert sent: " + ", ".join(channels)
        else:
            result_holder[0] = "NO REMOTE CHANNEL - alert saved locally only"
    except Exception as exc:  # keep camera monitoring if a remote service fails
        result_holder[0] = f"Alert delivery failed: {exc}"
        print(result_holder[0])


def run(config: Config, source=None) -> None:
    model = YOLO(config.model)
    camera_source = config.camera_index if source is None else source
    capture = cv2.VideoCapture(camera_source)
    if not capture.isOpened():
        raise RuntimeError(f"Could not open camera/video source: {camera_source}")

    detector = FallDetector(
        downward_speed_threshold=config.downward_speed_threshold,
        horizontal_ratio_threshold=config.horizontal_ratio_threshold,
        torso_angle_threshold=config.torso_angle_threshold,
        confirmation_seconds=config.confirmation_seconds,
        cancel_seconds=config.cancel_seconds,
    )
    notifier = CaregiverNotifier()
    if not notifier.has_remote_channel():
        print(
            "WARNING: No caregiver Telegram/SMS/webhook is configured; "
            "alerts stay local only."
        )
    channel_message = [""]
    last_status = DetectionStatus(FallState.MONITORING, False, 0.0)

    print("SmartGuard started. Press SPACE to cancel a possible fall alert; Q to quit.")
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            result = model.predict(frame, conf=config.confidence, verbose=False)[0]
            observation, box, pose = _primary_pose(result)
            if observation is not None:
                last_status = detector.update(observation)
                _draw_pose(frame, box, pose)
            else:
                last_status = detector.tick(time.monotonic())

            if last_status.should_alert:
                snapshot = ""
                if config.save_snapshot:
                    snapshot_dir = Path("data/snapshots")
                    snapshot_dir.mkdir(parents=True, exist_ok=True)
                    snapshot_file = snapshot_dir / f"fall_{datetime.now():%Y%m%d_%H%M%S}.jpg"
                    cv2.imwrite(str(snapshot_file), frame)
                    snapshot = str(snapshot_file.resolve())
                alert = build_alert(config.patient_name, config.location, snapshot)
                channel_message[0] = (
                    "Sending caregiver alert..."
                    if notifier.has_remote_channel()
                    else "NO REMOTE CHANNEL - alert saved locally only"
                )
                threading.Thread(
                    target=_send_alert,
                    args=(notifier, alert, channel_message),
                    daemon=True,
                ).start()

            _draw_status(frame, last_status, channel_message[0])
            cv2.imshow("SmartGuard Fall Detection", frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == 32:
                detector.cancel()
                last_status = DetectionStatus(FallState.MONITORING, False, 0.0)
                channel_message[0] = "Alert cancelled - person confirmed safe"
    finally:
        capture.release()
        cv2.destroyAllWindows()


def main() -> None:
    parser = argparse.ArgumentParser(description="SmartGuard webcam fall detector")
    parser.add_argument("--config", type=Path, default=Path("config.json"))
    parser.add_argument("--source", help="Video file for testing; omit for webcam")
    args = parser.parse_args()
    run(load_config(args.config), source=args.source)


if __name__ == "__main__":
    main()
