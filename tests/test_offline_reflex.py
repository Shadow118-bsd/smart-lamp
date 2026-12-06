"""
======================================================================================
  UNIT TEST SUITE: OFFLINE REFLEX ENGINE (FEATURE 2)
  Tests deterministic, edge-first reflex behaviors on the ESP32:
    1. Posture Hunching Alert (<25cm for >3s triggers alert, >=25cm resets)
    2. Ergonomic Study Overdue Alert (>45 min cumulative study reminder)
    3. Adaptive Dark Room Arrival (Auto ON when user sits in dark < 50 Lux)
    4. Network Health & Server Heartbeat Monitoring (>8s timeout -> Offline)
======================================================================================
"""

import unittest
import os
import re

class SimulatedOfflineReflexEngine:
    """Python simulation of the C++ OfflineReflexEngine in src/core/offline_reflex.h"""
    def __init__(self):
        self.is_offline = False
        self.last_hunch_alert_ms = 0
        self.hunch_start_ms = 0
        self.last_overdue_alert_ms = 0
        self.prev_presence = False
        self.last_server_heartbeat_ms = 0
        
        # Simulated Hardware State
        self.tof_online = True
        self.presence = False
        self.distance_cm = 45.0
        self.is_overdue = False
        self.lux = 300.0
        self.lamp_brightness = 0
        
        # Tracking triggered actions
        self.hunch_alerts_count = 0
        self.overdue_alerts_count = 0
        self.dark_arrivals_count = 0

    def record_server_heartbeat(self, now_ms):
        self.last_server_heartbeat_ms = now_ms
        self.is_offline = False

    def update(self, now_ms, wifi_connected=True):
        # 1. Network Health
        wifi_down = not wifi_connected
        server_silent = (now_ms - self.last_server_heartbeat_ms > 8000)
        self.is_offline = (wifi_down or server_silent)

        # 2. Ergonomic Posture Hunching Alert (<25cm for >3s)
        if self.tof_online and self.presence:
            if 1.0 <= self.distance_cm < 25.0:
                if self.hunch_start_ms == 0:
                    self.hunch_start_ms = now_ms
                elif now_ms - self.hunch_start_ms >= 3000:
                    if self.last_hunch_alert_ms == 0 or now_ms - self.last_hunch_alert_ms >= 10000:
                        self.last_hunch_alert_ms = now_ms
                        self.hunch_alerts_count += 1
            else:
                self.hunch_start_ms = 0
        else:
            self.hunch_start_ms = 0

        # 3. Ergonomic Study Overdue Alert (>45 min)
        if self.presence and self.is_overdue:
            if self.last_overdue_alert_ms == 0 or now_ms - self.last_overdue_alert_ms >= 120000:
                self.last_overdue_alert_ms = now_ms
                self.overdue_alerts_count += 1

        # 4. Adaptive Dark Arrival (<50 Lux)
        if self.presence and not self.prev_presence:
            if self.lux < 50.0 and self.lamp_brightness == 0:
                self.lamp_brightness = 80
                self.dark_arrivals_count += 1
        self.prev_presence = self.presence


class TestOfflineReflexEngine(unittest.TestCase):
    def setUp(self):
        self.engine = SimulatedOfflineReflexEngine()
        self.engine.record_server_heartbeat(0)

    def test_network_health_offline_detection(self):
        """Test offline status triggers after 8 seconds without heartbeat or when Wi-Fi down."""
        # Active heartbeat
        self.engine.update(now_ms=5000, wifi_connected=True)
        self.assertFalse(self.engine.is_offline, "Should be online when heartbeat < 8s and Wi-Fi OK")

        # Heartbeat timed out (>8000ms)
        self.engine.update(now_ms=9000, wifi_connected=True)
        self.assertTrue(self.engine.is_offline, "Should be offline when server silent > 8s")

        # Recovered heartbeat
        self.engine.record_server_heartbeat(9500)
        self.engine.update(now_ms=9600, wifi_connected=True)
        self.assertFalse(self.engine.is_offline, "Should recover to online on heartbeat")

        # Wi-Fi dropped
        self.engine.update(now_ms=10000, wifi_connected=False)
        self.assertTrue(self.engine.is_offline, "Should be offline immediately if Wi-Fi down")

    def test_posture_hunching_alert_logic(self):
        """Test hunching alert triggers only after sitting <25cm continuously for >3s."""
        self.engine.presence = True
        self.engine.distance_cm = 20.0 # < 25cm

        # Start hunching at t=1000ms
        self.engine.update(now_ms=1000)
        self.assertEqual(self.engine.hunch_alerts_count, 0, "No alert immediately")

        # At t=2500ms (1.5s): Still no alert
        self.engine.update(now_ms=2500)
        self.assertEqual(self.engine.hunch_alerts_count, 0, "No alert before 3 seconds")

        # At t=4100ms (>3s): Triggers alert #1
        self.engine.update(now_ms=4100)
        self.assertEqual(self.engine.hunch_alerts_count, 1, "Alert #1 should trigger after 3s hunching")

        # At t=6000ms: Debounce interval (10s) prevents repetitive spam
        self.engine.update(now_ms=6000)
        self.assertEqual(self.engine.hunch_alerts_count, 1, "Should not spam alert within 10s window")

        # User straightens back (dist = 45cm) at t=8000ms
        self.engine.distance_cm = 45.0
        self.engine.update(now_ms=8000)
        self.assertEqual(self.engine.hunch_start_ms, 0, "Hunch timer must reset when distance >= 25cm")

    def test_overdue_study_reminder(self):
        """Test overdue reminder chimes every 2 minutes when 45-min limit reached."""
        self.engine.presence = True
        self.engine.is_overdue = True

        self.engine.update(now_ms=1000)
        self.assertEqual(self.engine.overdue_alerts_count, 1, "First overdue reminder should trigger")

        # 60s later: no spam
        self.engine.update(now_ms=61000)
        self.assertEqual(self.engine.overdue_alerts_count, 1, "Should not spam within 2-minute cooldown")

        # 121s later: triggers reminder #2
        self.engine.update(now_ms=122000)
        self.assertEqual(self.engine.overdue_alerts_count, 2, "Second reminder should trigger after 2 minutes")

    def test_adaptive_dark_arrival(self):
        """Test auto-turning ON lamp to 80% when arriving at a dark desk (<50 Lux)."""
        self.engine.presence = False
        self.engine.prev_presence = False
        self.engine.lux = 25.0 # Dark room (<50 Lux)
        self.engine.lamp_brightness = 0 # OFF

        # User arrives at desk
        self.engine.presence = True
        self.engine.update(now_ms=1000)

        self.assertEqual(self.engine.lamp_brightness, 80, "Lamp should auto turn ON to 80% on dark arrival")
        self.assertEqual(self.engine.dark_arrivals_count, 1, "Dark arrival counter should be 1")

        # Bright room test: User leaves and arrives when room is bright (150 Lux)
        self.engine.presence = False
        self.engine.update(now_ms=2000)
        self.engine.lamp_brightness = 0
        self.engine.lux = 150.0 # Bright daylight

        self.engine.presence = True
        self.engine.update(now_ms=3000)
        self.assertEqual(self.engine.lamp_brightness, 0, "Lamp should remain OFF if ambient light is sufficient")


class TestOfflineReflexSourceCode(unittest.TestCase):
    def setUp(self):
        header_path = os.path.join(os.path.dirname(__file__), "..", "src", "core", "offline_reflex.h")
        with open(header_path, "r", encoding="utf-8") as f:
            self.code = f.read()

    def test_offline_reflex_thresholds(self):
        """Verify the calibrated thresholds in C++ header match project requirements."""
        self.assertIn("dist < 25.0f", self.code, "Posture hunching threshold must be 25cm")
        self.assertIn("now - m_hunch_start_ms >= 3000", self.code, "Hunching duration must be 3 seconds")
        self.assertIn("ambient_lux < 50.0f", self.code, "Dark room threshold must be 50 Lux")
        self.assertIn("now - m_last_server_heartbeat_ms > 8000", self.code, "Server heartbeat timeout must be 8s")
        self.assertIn("recordServerHeartbeat", self.code, "Must have recordServerHeartbeat method")

    def test_dark_arrival_chime_oled_safe(self):
        """Verify Reflex #3 dark-arrival chime uses low amplitude (<=0.10) and shields OLED."""
        m = re.search(r"play_tone\s*\(\s*1046\.5f\s*,\s*\d+\s*,\s*([0-9.]+)f?\s*\)", self.code)
        self.assertIsNotNone(m, "Dark arrival chime play_tone(1046.5f, ...) not found")
        amp = float(m.group(1))
        self.assertLessEqual(amp, 0.10, f"Dark arrival chime amplitude {amp} exceeds 0.10 breadboard OLED safety limit")
        self.assertGreaterEqual(self.code.count("enforce_hardware_shield()"), 3,
                                "All 3 audio reflexes (hunch, overdue, dark arrival) must call enforce_hardware_shield()")


if __name__ == "__main__":
    unittest.main()
