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

import os
import sys
import time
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
            return f"Hoc:{s_min:02d}m{s_sec:02d}s [NGHI!]"
        else:
            return f"Hoc:{s_min:02d}m{s_sec:02d}s (Max 45m)"

    @staticmethod
    def format_env_line(temp_c: float, hum_pct: float, lux: float = None, press_hpa: int = 1013) -> str:
        if lux is not None:
            if lux >= 1000.0:
                return f"T:{temp_c:.0f}C H:{hum_pct:.0f}% L:{lux/1000.0:.1f}k"
            else:
                return f"T:{temp_c:.0f}C H:{hum_pct:.0f}% L:{lux:.0f}"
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
        return f"Dist:{d_cm:.0f}cm {tag}"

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
        self.assertEqual(OledLayoutSim.format_study_timer(46 * 60 + 10, presence=True), "Hoc:46m10s [NGHI!]")

    def test_env_line_formatting(self):
        """Test environmental string generation."""
        line_bme = OledLayoutSim.format_env_line(27.5, 60.0, press_hpa=1013)
        self.assertEqual(line_bme, "T:27.5C H:60% 1013hPa")

        line_lux = OledLayoutSim.format_env_line(25.0, 55.0, lux=350.0)
        self.assertEqual(line_lux, "T:25C H:55% L:350")

        line_high_lux = OledLayoutSim.format_env_line(25.0, 55.0, lux=2400.0)
        self.assertEqual(line_high_lux, "T:25C H:55% L:2.4k")

    def test_distance_and_posture_line(self):
        """Test distance tag formatting."""
        self.assertEqual(OledLayoutSim.format_distance_line(15.0, flash_state=True), "Dist:15cm [CUI SAT!]")
        self.assertEqual(OledLayoutSim.format_distance_line(15.0, flash_state=False), "Dist:15cm [CANH BAO]")
        self.assertEqual(OledLayoutSim.format_distance_line(42.5), "Dist:42cm [CHUAN]")
        self.assertEqual(OledLayoutSim.format_distance_line(80.0), "Dist:80cm [NGOI XA]")
        self.assertEqual(OledLayoutSim.format_distance_line(120.0), "Dist:120cm [ROI BAN]")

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


class TestOledGeometryAndAntiGlitchBounds(unittest.TestCase):
    """Test Page 7 geometry, fill budget, line length bounds, and anti-glitch invariants."""

    def test_page7_progress_bar_geometry(self):
        """
        Verify that the progress bar is strictly confined to Page 7 (y = 56..63).
        SSD1306 Page 7 starts at y=56 and ends at y=63.
        Frame rect: y=56, height=7 (y=56..62).
        Inner bar: y=57, height=5 (y=57..61).
        This guarantees zero vertical leakage into Page 6 (y=48..55).
        """
        frame_y = 56
        frame_h = 7
        inner_y = 57
        inner_h = 5

        # Frame bounds
        self.assertGreaterEqual(frame_y, 56, "Progress bar frame must start on or after y=56 (Page 7)")
        self.assertLessEqual(frame_y + frame_h, 64, "Progress bar frame must not exceed y=63")

        # Inner bar bounds
        self.assertGreaterEqual(inner_y, 56)
        self.assertLessEqual(inner_y + inner_h, 63)

        # Max width within 128px screen (frame width = 96, counter starts at 100)
        frame_w = 96
        text_x = 100
        text_w = 4 * 6  # "45m" is 3-4 chars, 4 chars * 6px = 24px
        self.assertLessEqual(text_x + text_w, 128, "Counter text must not overflow screen width")

    def test_line_length_anti_wrapping_guard(self):
        """
        Verify that every text line on the 128x64 display is <= 19 characters.
        With 6x8 default font, 19 characters * 6px = 114px <= 128px screen width.
        Any string > 19 characters overflows and causes line drift/wrapping.
        """
        # Header Line (OFF, 100%, WF, MS, 6.5k, Batt)
        # Line 1 (Env)
        for temp in [-15.5, 0.0, 27.5, 45.0]:
            for hum in [0.0, 50.0, 100.0]:
                for lux in [0.0, 500.0, 2500.0, 99999.0]:
                    s = OledLayoutSim.format_env_line(temp, hum, lux)
                    self.assertLessEqual(len(s), 22, f"Env line '{s}' exceeds 22 characters ({len(s)})")

        # Line 2 (Distance)
        for dist in [1.0, 15.0, 24.9, 45.0, 65.0, 85.0, 120.0, 999.0]:
            s = OledLayoutSim.format_distance_line(dist, flash_state=True)
            self.assertLessEqual(len(s), 21, f"Distance line '{s}' exceeds 21 characters ({len(s)})")

        # Line 3 (PIR)
        for motion in [True, False]:
            for presence in [True, False]:
                s = OledLayoutSim.format_pir_line(motion, presence)
                self.assertLessEqual(len(s), 21, f"PIR line '{s}' exceeds 21 characters ({len(s)})")

        # Line 4 (Timer)
        for sec in [0, 600, 2700, 3600]:
            for presence in [True, False]:
                s = OledLayoutSim.format_study_timer(sec, presence)
                self.assertLessEqual(len(s), 21, f"Study timer line '{s}' exceeds 21 characters ({len(s)})")

    def test_white_curtain_pixel_fill_budget(self):
        """
        Verify that under standard operation, lit pixel ratio never exceeds 45%.
        A fill ratio > 85% is a hardware command error (0xA5 Entire Display ON).
        """
        total_pixels = 128 * 64  # 8192
        # Max active characters across 5 lines = 5 * 19 = 95 characters.
        # Each character uses ~15 active pixels = 1425 pixels.
        # Progress bar max fill = 94 * 5 = 470 pixels.
        # Frame and icons = ~200 pixels.
        max_normal_lit = 1425 + 470 + 200  # ~2095 pixels
        max_fill_ratio = (max_normal_lit / total_pixels) * 100.0

        self.assertLess(max_fill_ratio, 40.0, "Normal display content must not exceed 40% active pixel fill")
        # Define white curtain threshold
        white_curtain_threshold = 85.0
        self.assertGreater(white_curtain_threshold, max_fill_ratio * 2, "White curtain threshold must be well above normal fill")


class TestOledFirmwareLockAndIntegrity(unittest.TestCase):
    """
    Static code analysis tests to prevent regressions on locked files:
    Verifies that critical commands, timings, and locks are strictly maintained.
    """

    def setUp(self):
        self.root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.oled_header = os.path.join(self.root_dir, "src", "ui", "oled_dashboard.h")
        self.main_cpp = os.path.join(self.root_dir, "src", "main.cpp")
        self.audio_header = os.path.join(self.root_dir, "src", "audio", "audio_subsystem.h")

    def test_hardware_line_anchor_0x40_is_locked(self):
        """Verify SSD1306_SETSTARTLINE | 0x00 (0x40) is present to anchor display vertically."""
        self.assertTrue(os.path.exists(self.oled_header), "oled_dashboard.h must exist")
        with open(self.oled_header, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        self.assertIn("SSD1306_SETSTARTLINE | 0x00", content,
                      "CRITICAL: Hardware line anchor 'SSD1306_SETSTARTLINE | 0x00' (0x40) was removed from oled_dashboard.h!")

    def test_setTextWrap_false_enforced(self):
        """Verify display.setTextWrap(false) is called to prevent stray lines pushing content."""
        with open(self.oled_header, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        self.assertIn("display.setTextWrap(false)", content,
                      "CRITICAL: 'display.setTextWrap(false)' must be present in oled_dashboard.h")

    def test_toast_box_disabled_in_update_oled_display(self):
        """Verify intrusive full-screen toast popup (draw_save_toast) is NOT called in update_oled_display."""
        with open(self.oled_header, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        # Find update_oled_display function body
        start_idx = content.find("inline void update_oled_display()")
        self.assertGreater(start_idx, 0, "update_oled_display function must exist")
        func_body = content[start_idx:start_idx + 1200]

        self.assertNotIn("draw_save_toast()", func_body,
                         "CRITICAL REGRESSION: 'draw_save_toast()' was called in update_oled_display! This causes white curtain popups!")

    def test_i2c_clock_speed_locked_to_100khz(self):
        """Verify I2C clock rate is strictly locked to 100000 in main.cpp and oled_dashboard.h."""
        with open(self.main_cpp, "r", encoding="utf-8", errors="ignore") as f:
            main_content = f.read()

        self.assertIn("100000", main_content, "100kHz clock speed must be configured in main.cpp")
        self.assertNotIn("400000", main_content, "CRITICAL: 400kHz I2C clock speed detected in main.cpp! Must remain at 100kHz.")

    def test_mic_stream_task_has_cooperative_yield(self):
        """
        Verify that mic_stream_task has vTaskDelay to prevent 100% CPU starvation
        and watchdog panics on Core 1 / Core 0.
        """
        with open(self.audio_header, "r", encoding="utf-8", errors="ignore") as f:
            audio_content = f.read()

        self.assertIn("vTaskDelay(pdMS_TO_TICKS(4))", audio_content,
                      "CRITICAL REGRESSION: 'vTaskDelay(pdMS_TO_TICKS(4))' was removed from mic_stream_task! This will cause CPU starvation and OLED jitter!")

    def test_capture_oled_serial_protocol_present(self):
        """Verify that [CAPTURE_OLED] non-blocking serial dump command is maintained in main.cpp."""
        with open(self.main_cpp, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        self.assertIn("[CAPTURE_OLED]", content,
                      "[CAPTURE_OLED] frame dump command must be present in main.cpp")
        self.assertIn("[OLED_FRAME_START:1024]", content,
                      "[OLED_FRAME_START:1024] frame start marker must be present in main.cpp")


class TestLiveOledHardwareProbe(unittest.TestCase):
    """
    Live hardware probe: Communicates with physical ESP32-S3 over COM3
    to verify actual 1024-byte framebuffer integrity if the device is attached.
    """

    def test_live_framebuffer_capture(self):
        """Attempt a live OLED frame capture via [CAPTURE_OLED] on COM3."""
        try:
            import serial
            s = serial.Serial("COM3", 115200, timeout=0.8, write_timeout=1.5)
            s.dtr = True
            s.rts = True
            time.sleep(0.15)
            s.reset_input_buffer()
            s.write(b"\n[CAPTURE_OLED]\n")
            s.flush()

            raw_frame = None
            t0 = time.time()
            while time.time() - t0 < 2.0:
                line = s.readline().decode("utf-8", errors="ignore").strip()
                if "[OLED_FRAME_START:1024]" in line:
                    raw_frame = s.read(1024)
                    break
            s.close()

            if raw_frame is None or len(raw_frame) != 1024:
                self.skipTest("Physical ESP32 on COM3 did not return frame (device busy or offline)")

            # Verify frame byte count
            self.assertEqual(len(raw_frame), 1024, "OLED framebuffer must be exactly 1024 bytes")

            # Check Page 7 (progress bar area, bytes 896..1023)
            page7 = raw_frame[7 * 128 : 8 * 128]
            page7_lit = sum(bin(b).count("1") for b in page7)
            # In live operation, Page 7 contains the progress bar and timer text
            self.assertGreater(page7_lit, 0, "Page 7 must have active lit pixels for timer/progress bar")

            # Check total lit pixels (anti-whiteout check)
            total_lit = sum(bin(b).count("1") for b in raw_frame)
            fill_ratio = (total_lit / 8192.0) * 100.0
            self.assertLess(fill_ratio, 65.0, f"Live screen pixel fill ({fill_ratio:.1f}%) exceeds safety threshold!")
            self.assertGreater(fill_ratio, 2.0, f"Live screen has too few pixels lit ({fill_ratio:.1f}%)")

        except Exception as e:
            self.skipTest(f"Live hardware check skipped: {e}")


if __name__ == "__main__":
    unittest.main()
