import unittest

from smartguard.detector import FallDetector, FallState, PoseObservation


def pose(t, y, height=200, ratio=0.35, angle=5):
    return PoseObservation(t, y, height, ratio, angle)


class FallDetectorTests(unittest.TestCase):
    def make_detector(self):
        return FallDetector(
            downward_speed_threshold=0.5,
            confirmation_seconds=1.0,
            cancel_seconds=2.0,
        )

    def test_lying_person_at_start_does_not_alert(self):
        detector = self.make_detector()
        for t in (0, 1, 2, 5):
            status = detector.update(pose(t, 300, ratio=1.4, angle=80))
        self.assertEqual(status.state, FallState.MONITORING)
        self.assertFalse(status.should_alert)

    def test_fall_is_confirmed_then_alerted(self):
        detector = self.make_detector()
        detector.update(pose(0.0, 100))
        status = detector.update(pose(0.5, 180, ratio=1.1, angle=75))
        self.assertEqual(status.state, FallState.VERIFYING)
        status = detector.update(pose(1.6, 185, ratio=1.2, angle=80))
        self.assertEqual(status.state, FallState.COUNTDOWN)
        status = detector.update(pose(3.7, 185, ratio=1.2, angle=80))
        self.assertEqual(status.state, FallState.ALERT_SENT)
        self.assertTrue(status.should_alert)

    def test_stumble_that_recovers_is_not_alerted(self):
        detector = self.make_detector()
        detector.update(pose(0.0, 100))
        detector.update(pose(0.5, 180, ratio=1.1, angle=75))
        status = detector.update(pose(0.9, 140, ratio=0.4, angle=10))
        self.assertEqual(status.state, FallState.MONITORING)

    def test_countdown_can_be_cancelled(self):
        detector = self.make_detector()
        detector.update(pose(0.0, 100))
        detector.update(pose(0.5, 180, ratio=1.1, angle=75))
        detector.update(pose(1.6, 185, ratio=1.2, angle=80))
        detector.cancel()
        self.assertEqual(detector.state, FallState.MONITORING)

    def test_countdown_continues_when_pose_is_lost(self):
        detector = self.make_detector()
        detector.update(pose(0.0, 100))
        detector.update(pose(0.5, 180, ratio=1.1, angle=75))
        detector.update(pose(1.6, 185, ratio=1.2, angle=80))
        status = detector.tick(3.7)
        self.assertEqual(status.state, FallState.ALERT_SENT)
        self.assertTrue(status.should_alert)


if __name__ == "__main__":
    unittest.main()
