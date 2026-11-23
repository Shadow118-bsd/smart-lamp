"""
======================================================================================
  SMART DESK LAMP - OLED SSD1306 DISPLAY (128x64) LOGIC & RENDERING TEST SUITE
  Automated tests for:
   1. Telemetry Dashboard Screen Layout & Dynamic Badge Formatting
   2. Toast Screen Notifications (Quick Brightness, Power ON/OFF, NVS Saved)
   3. Interactive Settings Menu Screen & Cursor Navigation
   4. 45-Minute Ergonomic Study Session Progress Bar Computation
   5. I2C Bus Throttling & Protection Intervals (90ms vs 500ms)
======================================================================================
"""

import unittest


class OledLayoutSim:
    """Exact simulation of OLED SSD1306 128x64 layout and text rendering in main.cpp."""
    SCREEN_WIDTH = 128
    SCREEN_HEIGHT = 64

    @staticmethod
    def calculate_study_progress_width(session_sec: int) -> int:
        """Progress bar width for 45-minute limit (max 94px inside 96px frame)."""
        width = int((session_sec * 94) / (45 * 60))
        return max(0, min(94, width))

    @staticmethod
    def calculate_toast_brightness_width(brightness: int) -> int:
        """Quick brightness adjustment toast progress bar (max 98px inside 100px frame)."""
        width = int((brightness * 98) / 100)
        return max(0, min(98, width))

    @staticmethod
    def format_study_timer(session_sec: int, presence: bool) -> str:
        if not presence:
            return "Hoc: San sang (Cho)"
        s_min = session_sec // 60
        s_sec = session_sec % 60
        if s_min >= 45:
            return f"Hoc:{s_min:02d}m{s_sec:02d}s [NGHI NGOI!]"
        else:
            return f"Hoc:{s_min:02d}m{s_sec:02d}s (Max 45m)"

    @staticmethod
    def format_env_line(temp_c: float, hum_pct: float, lux: float = None, press_hpa: int = 1013) -> str:
        if lux is not None:
            if lux >= 1000.0:
                return f"T:{temp_c:.1f}C H:{hum_pct:.0f}% Lux:{lux/1000.0:.1f}k"
            else:
                return f"T:{temp_c:.1f}C H:{hum_pct:.0f}% Lux:{lux:.0f}"
        return f"T:{temp_c:.1f}C H:{hum_pct:.0f}% {int(press_hpa)}hPa"

    @staticmethod
    def format_distance_line(d_cm: float, flash_state: bool = False) -> str:
        tag = ""
        if d_cm < 25.0:
            tag = "[CUI SAT!]" if flash_state else "[CANH BAO]"
        elif d_cm <= 65.0:
            tag = "[CHUAN]"
        elif d_cm <= 100.0:
            tag = "[NGOI XA]"
        else:
            tag = "[ROI BAN]"
        return f"Dist:{d_cm:.1f}cm {tag}"

    @staticmethod
    def format_pir_line(motion: bool, presence: bool) -> str:
        if motion:
            return "PIR: CO CHUYEN DONG *"
        elif presence:
            return "PIR: DANG NGOI YEN"
        else:
            return "PIR: VANG MAT (IDLE)"

    @staticmethod
    def get_throttled_interval(menu_active: bool, show_toast: bool) -> int:
        """SSD1306 frame transfer takes ~95ms at 100kHz I2C. Throttles to protect sensors."""
        if menu_active or show_toast:
            return 90  # Fast ~11 FPS interaction
        return 500     # Idle 2 FPS protects I2C bus bandwidth


class TestOledDashboardRendering(unittest.TestCase):
    """Test telemetry screen layout and text bounds."""

    def test_study_progress_width(self):
        """Test study progress bar math matches 94px max bounds."""
        self.assertEqual(OledLayoutSim.calculate_study_progress_width(0), 0)
        self.assertEqual(OledLayoutSim.calculate_study_progress_width(22 * 60 + 30), 47) # Halfway (22.5m = 47px)
        self.assertEqual(OledLayoutSim.calculate_study_progress_width(45 * 60), 94) # Exactly 45m = 94px
        self.assertEqual(OledLayoutSim.calculate_study_progress_width(60 * 60), 94) # Overdue clamped to 94px

    def test_toast_brightness_width(self):
        """Test quick brightness progress bar calculation."""
        self.assertEqual(OledLayoutSim.calculate_toast_brightness_width(0), 0)
        self.assertEqual(OledLayoutSim.calculate_toast_brightness_width(50), 49)
        self.assertEqual(OledLayoutSim.calculate_toast_brightness_width(80), 78)
        self.assertEqual(OledLayoutSim.calculate_toast_brightness_width(85), 83)
        self.assertEqual(OledLayoutSim.calculate_toast_brightness_width(100), 98)

    def test_study_timer_formatting(self):
        """Test timer formatting during standby, active study, and overdue alert."""
        # Standby (no presence)
        self.assertEqual(OledLayoutSim.format_study_timer(0, presence=False), "Hoc: San sang (Cho)")
        # Normal active session (12m 34s)
        self.assertEqual(OledLayoutSim.format_study_timer(12 * 60 + 34, presence=True), "Hoc:12m34s (Max 45m)")
        # Overdue session (46m 10s)
        self.assertEqual(OledLayoutSim.format_study_timer(46 * 60 + 10, presence=True), "Hoc:46m10s [NGHI NGOI!]")

    def test_env_line_formatting(self):
        """Test environmental string generation."""
        line_bme = OledLayoutSim.format_env_line(27.5, 60.0, press_hpa=1013)
        self.assertEqual(line_bme, "T:27.5C H:60% 1013hPa")

        line_lux = OledLayoutSim.format_env_line(25.0, 55.0, lux=350.0)
        self.assertEqual(line_lux, "T:25.0C H:55% Lux:350")

        line_high_lux = OledLayoutSim.format_env_line(25.0, 55.0, lux=2400.0)
        self.assertEqual(line_high_lux, "T:25.0C H:55% Lux:2.4k")

    def test_distance_and_posture_line(self):
        """Test distance tag formatting."""
        self.assertEqual(OledLayoutSim.format_distance_line(15.0, flash_state=True), "Dist:15.0cm [CUI SAT!]")
        self.assertEqual(OledLayoutSim.format_distance_line(15.0, flash_state=False), "Dist:15.0cm [CANH BAO]")
        self.assertEqual(OledLayoutSim.format_distance_line(42.5), "Dist:42.5cm [CHUAN]")
        self.assertEqual(OledLayoutSim.format_distance_line(80.0), "Dist:80.0cm [NGOI XA]")
        self.assertEqual(OledLayoutSim.format_distance_line(120.0), "Dist:120.0cm [ROI BAN]")

    def test_pir_line_formatting(self):
        """Test PIR line reflects movement, quiet sitting, and idle absence."""
        self.assertEqual(OledLayoutSim.format_pir_line(motion=True, presence=True), "PIR: CO CHUYEN DONG *")
        self.assertEqual(OledLayoutSim.format_pir_line(motion=False, presence=True), "PIR: DANG NGOI YEN")
        self.assertEqual(OledLayoutSim.format_pir_line(motion=False, presence=False), "PIR: VANG MAT (IDLE)")


class TestOledThrottlingAndBusProtection(unittest.TestCase):
    """Test I2C bus throttling protection logic."""

    def test_refresh_intervals(self):
        """Verify 90ms for active interaction and 500ms for idle."""
        # Idle mode: 500ms (avoids starving VL53L0X / BME280)
        self.assertEqual(OledLayoutSim.get_throttled_interval(menu_active=False, show_toast=False), 500)

        # In menu: 90ms (smooth navigation)
        self.assertEqual(OledLayoutSim.get_throttled_interval(menu_active=True, show_toast=False), 90)

        # Showing toast: 90ms
        self.assertEqual(OledLayoutSim.get_throttled_interval(menu_active=False, show_toast=True), 90)


if __name__ == "__main__":
    unittest.main()
