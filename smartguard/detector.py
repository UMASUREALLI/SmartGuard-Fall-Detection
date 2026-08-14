"""Testable fall-event state machine.

The detector deliberately requires both a fast downward movement and a sustained
horizontal posture. A person who was already lying down when monitoring starts
will therefore not trigger an alert.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class FallState(str, Enum):
    MONITORING = "monitoring"
    VERIFYING = "verifying"
    COUNTDOWN = "countdown"
    ALERT_SENT = "alert_sent"


@dataclass(frozen=True)
class PoseObservation:
    timestamp: float
    center_y: float
    body_height: float
    box_aspect_ratio: float
    torso_angle_from_vertical: Optional[float]


@dataclass(frozen=True)
class DetectionStatus:
    state: FallState
    lying: bool
    downward_speed: float
    countdown_remaining: Optional[float] = None
    should_alert: bool = False


class FallDetector:
    """Detect a likely fall and provide a cancellable alert countdown."""

    def __init__(
        self,
        downward_speed_threshold: float = 0.65,
        horizontal_ratio_threshold: float = 0.9,
        torso_angle_threshold: float = 55.0,
        confirmation_seconds: float = 1.5,
        cancel_seconds: float = 10.0,
        motion_memory_seconds: float = 1.25,
        cooldown_seconds: float = 20.0,
    ) -> None:
        self.downward_speed_threshold = downward_speed_threshold
        self.horizontal_ratio_threshold = horizontal_ratio_threshold
        self.torso_angle_threshold = torso_angle_threshold
        self.confirmation_seconds = confirmation_seconds
        self.cancel_seconds = cancel_seconds
        self.motion_memory_seconds = motion_memory_seconds
        self.cooldown_seconds = cooldown_seconds

        self.state = FallState.MONITORING
        self._previous: Optional[PoseObservation] = None
        self._rapid_motion_until = float("-inf")
        self._candidate_since: Optional[float] = None
        self._countdown_since: Optional[float] = None
        self._alert_time: Optional[float] = None
        self._last_lying = False

    def _is_lying(self, observation: PoseObservation) -> bool:
        torso_horizontal = (
            observation.torso_angle_from_vertical is not None
            and observation.torso_angle_from_vertical >= self.torso_angle_threshold
        )
        return (
            observation.box_aspect_ratio >= self.horizontal_ratio_threshold
            or torso_horizontal
        )

    def _downward_speed(self, observation: PoseObservation) -> float:
        previous = self._previous
        if previous is None:
            return 0.0
        elapsed = observation.timestamp - previous.timestamp
        if elapsed <= 0 or elapsed > 1.0:
            return 0.0
        scale = max((observation.body_height + previous.body_height) / 2.0, 1.0)
        return (observation.center_y - previous.center_y) / scale / elapsed

    def update(self, observation: PoseObservation) -> DetectionStatus:
        now = observation.timestamp
        speed = self._downward_speed(observation)
        lying = self._is_lying(observation)
        self._last_lying = lying

        if speed >= self.downward_speed_threshold:
            self._rapid_motion_until = now + self.motion_memory_seconds

        should_alert = False
        countdown_remaining: Optional[float] = None

        if self.state == FallState.MONITORING:
            if lying and now <= self._rapid_motion_until:
                self.state = FallState.VERIFYING
                self._candidate_since = now

        elif self.state == FallState.VERIFYING:
            if not lying:
                self._reset_to_monitoring()
            elif (
                self._candidate_since is not None
                and now - self._candidate_since >= self.confirmation_seconds
            ):
                self.state = FallState.COUNTDOWN
                self._countdown_since = now
                countdown_remaining = self.cancel_seconds

        elif self.state == FallState.COUNTDOWN:
            countdown_start = self._countdown_since if self._countdown_since is not None else now
            elapsed = now - countdown_start
            countdown_remaining = max(0.0, self.cancel_seconds - elapsed)
            if elapsed >= self.cancel_seconds:
                self.state = FallState.ALERT_SENT
                self._alert_time = now
                should_alert = True
                countdown_remaining = None

        elif self.state == FallState.ALERT_SENT:
            if (
                not lying
                and self._alert_time is not None
                and now - self._alert_time >= self.cooldown_seconds
            ):
                self._reset_to_monitoring()

        self._previous = observation
        return DetectionStatus(
            state=self.state,
            lying=lying,
            downward_speed=speed,
            countdown_remaining=countdown_remaining,
            should_alert=should_alert,
        )

    def tick(self, timestamp: float) -> DetectionStatus:
        """Advance an active countdown even while the pose is temporarily lost."""
        countdown_remaining: Optional[float] = None
        should_alert = False
        if self.state == FallState.COUNTDOWN:
            countdown_start = (
                self._countdown_since if self._countdown_since is not None else timestamp
            )
            elapsed = timestamp - countdown_start
            countdown_remaining = max(0.0, self.cancel_seconds - elapsed)
            if elapsed >= self.cancel_seconds:
                self.state = FallState.ALERT_SENT
                self._alert_time = timestamp
                countdown_remaining = None
                should_alert = True
        return DetectionStatus(
            state=self.state,
            lying=self._last_lying,
            downward_speed=0.0,
            countdown_remaining=countdown_remaining,
            should_alert=should_alert,
        )

    def cancel(self) -> None:
        """Cancel a pending alert after the monitored person confirms safety."""
        if self.state in (FallState.VERIFYING, FallState.COUNTDOWN):
            self._reset_to_monitoring()

    def _reset_to_monitoring(self) -> None:
        self.state = FallState.MONITORING
        self._rapid_motion_until = float("-inf")
        self._candidate_since = None
        self._countdown_since = None
        self._alert_time = None
