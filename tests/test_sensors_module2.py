"""
======================================================================================
  SMART DESK LAMP - MODULE 2: SENSOR TELEMETRY & CONTEXT ENGINE LOGIC TESTS
  Comprehensive Unit Verification Suite for:
   1. VL53L0X Laser Distance & Anti-Spiking Hysteresis Filter
   2. BME280 Environmental Sensor & Comfort Evaluation Engine
   3. PIR Motion & Tight Sensor Fusion Presence Engine (Study Timer & Overdue Alert)
   4. Sensor Telemetry JSON Serialization & Schema Compliance
======================================================================================
"""

import math
import unittest
import json


class VL53L0XFilterSim:
    """Exact simulation of VL53L0X filtering and hysteresis in SensorsManager."""
    def __init__(self):
        self.distance_cm = 45.0
        self.raw_distance_cm = 45.0
        self.consecutive_8190 = 0
        self.consecutive_timeouts = 0
        self.recovery_count = 0

    def process_raw_sample(self, dist_mm: int, timed_out: bool = False):
        if timed_out or dist_mm == 65535:
            self.consecutive_timeouts += 1
            if self.consecutive_timeouts >= 20:
                # Real I2C deadlock (>1.2s sustained timeout): recover continuous ranging
                self.consecutive_timeouts = 0
                self.recovery_count += 1
        elif dist_mm == 0 or dist_mm < 35:
            # Touching lens or blind zone (< 3.5cm) -> Instant clamp to 1.0cm [CUI SAT!]
            self.consecutive_timeouts = 0
            self.consecutive_8190 = 0
            self.raw_distance_cm = 1.0
            self.distance_cm = 1.0
        elif dist_mm >= 8190:
            self.consecutive_timeouts = 0
            self.consecutive_8190 += 1
            if self.consecutive_8190 < 6:
                # Hold previous distance for first ~300ms (< 6 frames)
                pass
            else:
                # Sustained 8190 (>= 6 frames, >= 300ms): ramp to 120.0cm [ROI BAN]
                self.raw_distance_cm = 120.0
                self.distance_cm = (0.40 * 120.0) + (0.60 * self.distance_cm)
        else:
            # Valid measurement in millimeters (35mm to 1200mm)
            self.consecutive_timeouts = 0
            self.consecutive_8190 = 0
            self.raw_distance_cm = dist_mm / 10.0
            # Responsive filter: 60% new value, 40% history
            self.distance_cm = (0.60 * self.raw_distance_cm) + (0.40 * self.distance_cm)

        return self.distance_cm

    @staticmethod
    def classify_posture(distance_cm: float) -> str:
        if distance_cm < 25.0:
            return "[CUI SAT!]"
        elif distance_cm <= 65.0:
            return "[CHUAN]"
        elif distance_cm <= 100.0:
            return "[NGOI XA]"
        else:
            return "[ROI BAN]"


class BME280EngineSim:
    """Simulation of BME280 environmental processing and comfort evaluation."""
    def __init__(self):
        self.temperature = 27.5
        self.humidity = 60.0
        self.pressure = 1013.2

    def update_readings(self, t: float, h: float, p: float):
        if not math.isnan(t) and -30.0 < t < 70.0:
            self.temperature = t
        if not math.isnan(h) and 0.0 <= h <= 100.0:
            self.humidity = h
        if not math.isnan(p) and 400.0 < p < 1150.0:
            self.pressure = p

    @property
    def comfort_status(self) -> str:
        t = self.temperature
        h = self.humidity
        if 22.0 <= t <= 28.0 and 45.0 <= h <= 65.0:
            return "Lý tưởng (Dễ chịu)"
        elif t > 28.0:
            return "Hơi nóng"
        elif t < 22.0:
            return "Hơi lạnh"
        else:
            return "Bình thường"


class PresenceFusionSim:
    """Exact simulation of PIR + ToF sensor fusion and study timer in SensorsManager."""
    def __init__(self):
        self.presence = False
        self.motion_detected = False
        self.session_start_ms = 0
        self.last_motion_ms = 0
        self.last_presence_confirm_ms = 0
        self.empty_desk_start_ms = 0
        self.tof_online = True

    def update(self, now_ms: int, pir_raw: bool, distance_cm: float):
        self.motion_detected = pir_raw
        if self.motion_detected:
            self.last_motion_ms = now_ms

        tof_in_sitting_zone = (self.tof_online and distance_cm <= 80.0)
        tof_empty_desk = (self.tof_online and distance_cm > 85.0)

        if not self.presence:
            # Condition to ENTER presence: Requires PIR motion AND ToF in sitting zone (<=80cm)
            if self.motion_detected and (tof_in_sitting_zone or not self.tof_online):
                self.presence = True
                self.session_start_ms = now_ms
                self.last_presence_confirm_ms = now_ms
                self.empty_desk_start_ms = 0
        else:
            # User is currently PRESENT:
            if tof_empty_desk:
                # User left the desk (>85cm). Room motion must NOT refresh presence!
                if self.empty_desk_start_ms == 0:
                    self.empty_desk_start_ms = now_ms
                elif now_ms - self.empty_desk_start_ms >= 4000:
                    # Sustained empty desk for 4 seconds -> Fast departure!
                    self.presence = False
                    self.empty_desk_start_ms = 0
            else:
                self.empty_desk_start_ms = 0
                if self.motion_detected:
                    self.last_presence_confirm_ms = now_ms
                elif tof_in_sitting_zone:
                    # Sitting quietly studying without motion: keep confirmed up to 3 minutes
                    if now_ms - self.last_motion_ms < 180000:
                        self.last_presence_confirm_ms = now_ms

                timeout_limit = 20000 if not self.tof_online else 180000
                if now_ms - self.last_presence_confirm_ms > timeout_limit:
                    self.presence = False

    def get_session_seconds(self, now_ms: int) -> int:
        if not self.presence:
            return 0
        return max(0, (now_ms - self.session_start_ms) // 1000)

    def is_overdue(self, now_ms: int) -> bool:
        return self.get_session_seconds(now_ms) >= (45 * 60)


class TestVL53L0XDistanceAndHysteresis(unittest.TestCase):
    """Unit tests for VL53L0X distance reading and anti-spiking hysteresis filter."""

    def setUp(self):
        self.sim = VL53L0XFilterSim()

    def test_normal_distance_smoothing_ema(self):
        """Test standard 60/40 Exponential Moving Average smoothing on valid range."""
        self.sim.distance_cm = 40.0
        # Feed raw 500mm = 50.0cm
        res1 = self.sim.process_raw_sample(500)
        # Expected: 0.60 * 50.0 + 0.40 * 40.0 = 46.0cm
        self.assertAlmostEqual(res1, 46.0, places=2)

        # Feed 500mm again: 0.60 * 50.0 + 0.40 * 46.0 = 48.4cm
        res2 = self.sim.process_raw_sample(500)
        self.assertAlmostEqual(res2, 48.4, places=2)

    def test_close_touch_blind_zone_clamped(self):
        """Test hand touching lens or blind zone (<35mm) clamps instantly to 1.0cm."""
        self.sim.distance_cm = 45.0
        res = self.sim.process_raw_sample(20) # 20mm < 35mm
        self.assertEqual(res, 1.0)
        self.assertEqual(self.sim.raw_distance_cm, 1.0)

        # Raw 0mm also clamps to 1.0cm
        res0 = self.sim.process_raw_sample(0)
        self.assertEqual(res0, 1.0)

    def test_transient_8190_hold_previous(self):
        """Test transient dropout (8190 for < 6 frames) holds previous distance without jumping."""
        self.sim.distance_cm = 42.5
        # Frames 1 through 5 of 8190
        for i in range(1, 6):
            res = self.sim.process_raw_sample(8190)
            self.assertEqual(res, 42.5, f"Frame {i} of 8190 must hold previous distance")
            self.assertEqual(self.sim.consecutive_8190, i)

    def test_sustained_8190_ramp_to_120cm(self):
        """Test sustained 8190 (>= 6 frames) ramps smoothly towards 120.0cm empty desk."""
        self.sim.distance_cm = 40.0
        # Trigger 5 transient frames
        for _ in range(5):
            self.sim.process_raw_sample(8190)
        self.assertEqual(self.sim.distance_cm, 40.0)

        # Frame 6 (sustained dropout): 0.40 * 120 + 0.60 * 40 = 48 + 24 = 72.0cm
        res6 = self.sim.process_raw_sample(8190)
        self.assertAlmostEqual(res6, 72.0, places=2)

        # Frame 7: 0.40 * 120 + 0.60 * 72 = 48 + 43.2 = 91.2cm
        res7 = self.sim.process_raw_sample(8190)
        self.assertAlmostEqual(res7, 91.2, places=2)

        # After 15 more frames, settles close to 120.0cm
        for _ in range(15):
            self.sim.process_raw_sample(8190)
        self.assertGreater(self.sim.distance_cm, 119.5)

    def test_i2c_timeout_recovery_after_20_frames(self):
        """Test that 20 consecutive timeouts trigger recovery reset without crashing."""
        for _ in range(19):
            self.sim.process_raw_sample(65535, timed_out=True)
        self.assertEqual(self.sim.recovery_count, 0)

        # 20th timeout triggers recovery
        self.sim.process_raw_sample(65535, timed_out=True)
        self.assertEqual(self.sim.recovery_count, 1)
        self.assertEqual(self.sim.consecutive_timeouts, 0)

    def test_posture_classification(self):
        """Test ergonomic posture classification based on distance."""
        self.assertEqual(VL53L0XFilterSim.classify_posture(1.0), "[CUI SAT!]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(24.9), "[CUI SAT!]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(25.0), "[CHUAN]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(50.0), "[CHUAN]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(65.0), "[CHUAN]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(75.0), "[NGOI XA]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(100.0), "[NGOI XA]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(105.0), "[ROI BAN]")
        self.assertEqual(VL53L0XFilterSim.classify_posture(120.0), "[ROI BAN]")


class TestBME280EnvironmentAndComfort(unittest.TestCase):
    """Unit tests for BME280 environmental reading validation and comfort evaluation."""

    def setUp(self):
        self.bme = BME280EngineSim()

    def test_valid_ranges_accepted(self):
        """Test reasonable temperature, humidity, and pressure values are accepted."""
        self.bme.update_readings(25.4, 55.0, 1012.8)
        self.assertAlmostEqual(self.bme.temperature, 25.4)
        self.assertAlmostEqual(self.bme.humidity, 55.0)
        self.assertAlmostEqual(self.bme.pressure, 1012.8)

    def test_corrupted_nan_rejected(self):
        """Test NaN or out-of-range sensor spikes are rejected and preserve previous value."""
        self.bme.update_readings(25.0, 50.0, 1010.0)
        # Attempt NaN update
        self.bme.update_readings(float('nan'), float('nan'), float('nan'))
        self.assertEqual(self.bme.temperature, 25.0)
        self.assertEqual(self.bme.humidity, 50.0)
        self.assertEqual(self.bme.pressure, 1010.0)

        # Attempt out of physical bounds
        self.bme.update_readings(999.0, 150.0, 2000.0)
        self.assertEqual(self.bme.temperature, 25.0)

    def test_comfort_evaluation_ideal(self):
        """Test ideal comfort: 22C <= T <= 28C and 45% <= H <= 65%."""
        self.bme.update_readings(25.0, 55.0, 1013.0)
        self.assertEqual(self.bme.comfort_status, "Lý tưởng (Dễ chịu)")
        self.bme.update_readings(22.0, 45.0, 1013.0)
        self.assertEqual(self.bme.comfort_status, "Lý tưởng (Dễ chịu)")
        self.bme.update_readings(28.0, 65.0, 1013.0)
        self.assertEqual(self.bme.comfort_status, "Lý tưởng (Dễ chịu)")

    def test_comfort_evaluation_hot_and_cold(self):
        """Test temperature alerts."""
        self.bme.update_readings(29.5, 60.0, 1013.0)
        self.assertEqual(self.bme.comfort_status, "Hơi nóng")

        self.bme.update_readings(20.0, 60.0, 1013.0)
        self.assertEqual(self.bme.comfort_status, "Hơi lạnh")


class TestPIRAndPresenceFusion(unittest.TestCase):
    """Unit tests for PIR motion + ToF distance sensor fusion and study timer."""

    def setUp(self):
        self.fusion = PresenceFusionSim()

    def test_arrival_requires_motion_and_sitting_zone(self):
        """Test presence requires BOTH PIR motion and ToF <= 80cm."""
        t = 1000
        # Motion detected, but ToF says empty desk (120cm) -> Do NOT enter presence
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=120.0)
        self.assertFalse(self.fusion.presence, "Background room motion with empty desk must not trigger presence")

        # User sits at desk (ToF 45cm) with motion -> Enter presence!
        t += 100
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=45.0)
        self.assertTrue(self.fusion.presence)
        self.assertEqual(self.fusion.session_start_ms, t)

    def test_quiet_study_presence_maintained(self):
        """Test user sitting quietly studying without motion maintains presence up to 3 minutes."""
        t = 1000
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=50.0)
        self.assertTrue(self.fusion.presence)

        # 60 seconds later, no motion, but ToF still shows 50cm -> Presence maintained!
        t += 60000
        self.fusion.update(now_ms=t, pir_raw=False, distance_cm=50.0)
        self.assertTrue(self.fusion.presence)

    def test_fast_departure_on_empty_desk_4s(self):
        """Test leaving desk (>85cm) for 4 consecutive seconds causes fast departure."""
        t = 1000
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=45.0)
        self.assertTrue(self.fusion.presence)

        # User walks away: ToF jumps to 120cm, but room PIR sees motion
        t += 1000
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=120.0)
        self.assertTrue(self.fusion.presence) # t=1s empty

        t += 2000
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=120.0)
        self.assertTrue(self.fusion.presence) # t=3s empty

        t += 2000 # Total 4.0s elapsed with empty desk
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=120.0)
        self.assertFalse(self.fusion.presence, "Presence must release after 4s empty desk even if room PIR detects motion")

    def test_study_session_timer_and_overdue_alert(self):
        """Test 45-minute cumulative study session timer and overdue alert."""
        t = 10000
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=50.0)
        self.assertEqual(self.fusion.get_session_seconds(t), 0)
        self.assertFalse(self.fusion.is_overdue(t))

        # 25 minutes (1500s) of study
        t += 1500 * 1000
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=50.0)
        self.assertEqual(self.fusion.get_session_seconds(t), 1500)
        self.assertFalse(self.fusion.is_overdue(t))

        # 45 minutes (2700s) -> Overdue alert triggers!
        t += 1200 * 1000
        self.fusion.update(now_ms=t, pir_raw=True, distance_cm=50.0)
        self.assertEqual(self.fusion.get_session_seconds(t), 2700)
        self.assertTrue(self.fusion.is_overdue(t))


class TestTelemetryJsonSerialization(unittest.TestCase):
    """Test standard telemetry JSON structure matching ESP32 firmware."""

    def test_telemetry_schema(self):
        telemetry = {
            "type": "SENSOR_TELEMETRY",
            "bme280": {"temp_c": 27.5, "humidity_pct": 60.0, "pressure_hpa": 1013.2, "hardware_online": True},
            "vl53l0x": {"distance_cm": 45.2, "is_user_near": True, "hardware_online": True},
            "pir": {"motion": True, "presence": True, "session_sec": 1280, "is_overdue": False},
            "speaker": {"status": "ONLINE", "pin_bclk": 10, "pin_lrc": 11, "pin_din": 12},
            "oled": {"status": "ONLINE"},
            "mic": {"status": "ONLINE", "active_listening": True, "peak": 0}
        }
        json_str = json.dumps(telemetry)
        parsed = json.loads(json_str)

        self.assertEqual(parsed["type"], "SENSOR_TELEMETRY")
        self.assertTrue(parsed["vl53l0x"]["is_user_near"])
        self.assertEqual(parsed["speaker"]["pin_bclk"], 10)
        self.assertEqual(parsed["bme280"]["temp_c"], 27.5)


if __name__ == "__main__":
    unittest.main()
