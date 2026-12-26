"""
======================================================================================
  SMART DESK LAMP — HISTORICAL BUG REGRESSION & GOLDEN LOGIC GUARD SUITE (SUITE 13)
  Comprehensive regression suite built directly from EVERY real-world hardware &
  firmware bug diagnosed and fixed from project start through the verified stable
  baseline (2026-12-08):

    [BUG-01] Core 1 Busy-Spin / TG0WDT_SYS_RST Random Reboots & Interrupt WDT
    [BUG-02] SoftAP 'SmartLamp-AI' RF Beacon Drop & Phone DHCP IP Failure
    [BUG-03] Universal 1-QR Smart Auto-Routing & Persistent QR Display
    [BUG-04] OLED Random Blackout, Charge-Pump Self-Heal & Welcome Boot Hold
    [BUG-05] False Auto-ON Lamp Reflex After Manual OFF (Dark Arrival Guard)
    [BUG-06] VL53L0X Permanently Stuck at 60.0 cm (150ms I2C Recovery Trap)
    [BUG-07] VL53L0X Phantom Distance Jumps (14..86..120cm) & Fast 20Hz Non-Blocking
    [BUG-08] Study Timer False Reset to 'San sang (cho)' While Sitting at Desk
    [BUG-09] Clean Commercial Web UI (Zero Emojis & Zero 'AI' Branding Marks)
======================================================================================
"""

import os
import re
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def read_src(rel_path: str) -> str:
    full_path = os.path.join(PROJECT_ROOT, rel_path)
    with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def extract_function_body(src: str, signature_regex: str) -> str:
    """Extract a C++ function body starting from signature_regex up to matching brace."""
    m = re.search(signature_regex, src)
    if not m:
        return ""
    start = src.find("{", m.end() - 1)
    if start == -1:
        return ""
    depth = 0
    for idx in range(start, len(src)):
        ch = src[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start : idx + 1]
    return src[start:]


def extract_raw_html(src: str, var_name: str) -> str:
    m = re.search(rf"{var_name}\[\]\s+PROGMEM\s*=\s*R\"rawhtml\((.*?)\)rawhtml\";", src, re.S)
    return m.group(1) if m else ""


def find_emojis(text: str):
    """Detect Unicode emojis, dingbats, arrows, pictographs, and variation selectors."""
    found = set()
    for ch in text:
        cp = ord(ch)
        if (
            0x1F000 <= cp <= 0x1FAFF
            or 0x2600 <= cp <= 0x27BF
            or 0x2300 <= cp <= 0x23FF
            or cp in (0xFE0F, 0x200D)
        ):
            found.add((ch, f"U+{cp:04X}"))
    return found


# ======================================================================================
#  EXACT BEHAVIORAL SIMULATORS MATCHING VERIFIED STABLE PRODUCTION FIRMWARE
# ======================================================================================

class GoldenVL53L0XHardwareGateSim:
    """Mirrors src/sensors_manager.h 20Hz Non-Blocking 12-Byte Hardware Status Gate."""

    def __init__(self, initial_cm: float = 45.0):
        self.distance_cm = initial_cm
        self.raw_distance_cm = initial_cm
        self.consecutive_8190 = 0
        self.consecutive_close = 0
        self.consecutive_valid = 0
        self.tof_med = [initial_cm, initial_cm, initial_cm]
        self.tof_med_idx = 0
        self.tof_med_filled = True

    def feed_frame(self, dist_mm: int, range_status: int) -> float:
        hw_valid = (range_status == 11)
        hw_min_range = (range_status in (8, 10))

        if dist_mm == 65535:
            return self.distance_cm
        elif (hw_valid and (dist_mm == 0 or dist_mm < 35)) or (hw_min_range and dist_mm < 50):
            self.consecutive_8190 = 0
            self.consecutive_valid = 0
            self.consecutive_close = min(255, self.consecutive_close + 1)
            if self.consecutive_close >= 2:
                self.raw_distance_cm = 1.0
                self.distance_cm = 1.0
                self.tof_med = [1.0, 1.0, 1.0]
                self.tof_med_filled = True
        elif (not hw_valid) or dist_mm >= 1250:
            self.consecutive_close = 0
            self.consecutive_valid = 0
            self.consecutive_8190 = min(255, self.consecutive_8190 + 1)
            if self.consecutive_8190 >= 8:
                self.raw_distance_cm = 120.0
                self.distance_cm = (0.45 * 120.0) + (0.55 * self.distance_cm)
        else:
            self.consecutive_close = 0
            self.consecutive_valid = min(255, self.consecutive_valid + 1)
            sample_cm = dist_mm / 10.0

            if self.consecutive_8190 >= 8 and self.consecutive_valid < 2:
                self.raw_distance_cm = sample_cm
                self.tof_med = [sample_cm, sample_cm, sample_cm]
                self.tof_med_idx = 0
                self.tof_med_filled = True
            else:
                fresh_reacquire = (self.consecutive_8190 >= 8)
                self.consecutive_8190 = 0
                self.raw_distance_cm = sample_cm

                if fresh_reacquire:
                    self.tof_med = [sample_cm, sample_cm, sample_cm]
                    self.tof_med_idx = 0
                    self.tof_med_filled = True
                    self.distance_cm = sample_cm
                else:
                    self.tof_med[self.tof_med_idx] = sample_cm
                    self.tof_med_idx = (self.tof_med_idx + 1) % 3
                    a, b, c = self.tof_med
                    if (a <= b <= c) or (c <= b <= a):
                        filtered_cm = b
                    elif (b <= a <= c) or (c <= a <= b):
                        filtered_cm = a
                    else:
                        filtered_cm = c
                    self.distance_cm = (0.75 * filtered_cm) + (0.25 * self.distance_cm)

        return self.distance_cm


class GoldenPresenceFusionSim:
    """Mirrors src/sensors_manager.h PIR-Safe Study Timer & Presence Engine."""

    def __init__(self):
        self.presence = False
        self.motion_detected = False
        self.tof_online = True
        self.session_start_ms = 0
        self.last_motion_ms = 0
        self.last_presence_confirm_ms = 0
        self.empty_desk_start_ms = 0

    def update(self, now_ms: int, pir_motion: bool, distance_cm: float):
        self.motion_detected = pir_motion
        if pir_motion:
            self.last_motion_ms = now_ms

        tof_in_sitting_zone = self.tof_online and distance_cm <= 80.0
        tof_empty_desk = self.tof_online and distance_cm > 85.0

        if not self.presence:
            if self.motion_detected and (tof_in_sitting_zone or not self.tof_online):
                self.presence = True
                self.session_start_ms = now_ms
                self.last_presence_confirm_ms = now_ms
                self.empty_desk_start_ms = 0
        else:
            if tof_empty_desk:
                if self.empty_desk_start_ms == 0:
                    self.empty_desk_start_ms = now_ms
                else:
                    pir_quiet = (not self.motion_detected) and ((now_ms - self.last_motion_ms) >= 5000)
                    empty_timeout_ms = 5000 if pir_quiet else 25000
                    if (now_ms - self.empty_desk_start_ms) >= empty_timeout_ms:
                        self.presence = False
                        self.empty_desk_start_ms = 0
            else:
                self.empty_desk_start_ms = 0
                if self.motion_detected:
                    self.last_presence_confirm_ms = now_ms
                elif tof_in_sitting_zone:
                    if (now_ms - self.last_motion_ms) < 180000:
                        self.last_presence_confirm_ms = now_ms

                timeout_limit = 20000 if not self.tof_online else 180000
                if (now_ms - self.last_presence_confirm_ms) > timeout_limit:
                    self.presence = False

    def session_seconds(self, now_ms: int) -> int:
        if not self.presence:
            return 0
        return max(0, (now_ms - self.session_start_ms) // 1000)


class GoldenDarkArrivalReflexSim:
    """Mirrors src/core/offline_reflex.h Reflex #3 (>=60s absence guard)."""

    def __init__(self):
        self.prev_presence = False
        self.absent_since_ms = 0
        self.brightness = 0
        self.auto_on_count = 0

    def update(self, now_ms: int, curr_presence: bool, ambient_lux: float):
        if not curr_presence:
            if self.absent_since_ms == 0:
                self.absent_since_ms = now_ms
        else:
            if (not self.prev_presence) and self.absent_since_ms > 0 and (now_ms - self.absent_since_ms >= 60000):
                if ambient_lux < 50.0 and self.brightness == 0:
                    self.brightness = 80
                    self.auto_on_count += 1
            self.absent_since_ms = 0
        self.prev_presence = curr_presence


# ======================================================================================
#  REGRESSION TEST SUITES (BUG-01 THROUGH BUG-09)
# ======================================================================================

class TestBug01_Core1WatchdogAndCpuYield(unittest.TestCase):
    """[BUG-01] Guard against TG0WDT_SYS_RST random reboots & CPU1 Interrupt WDT panics."""

    def setUp(self):
        self.main_cpp = read_src("src/main.cpp")
        self.loop_body = extract_function_body(self.main_cpp, r"void\s+loop\s*\(\s*\)")
        self.setup_body = extract_function_body(self.main_cpp, r"void\s+setup\s*\(\s*\)")

    def test_loop_yields_to_idle1_watchdog(self):
        self.assertIn(
            "vTaskDelay(pdMS_TO_TICKS(",
            self.loop_body,
            "loop() MUST yield via vTaskDelay() so IDLE1 feeds Core 1 Task Watchdog (prevents TG0WDT_SYS_RST).",
        )

    def test_no_high_frequency_softap_station_polling_in_loop(self):
        self.assertNotIn(
            "softAPgetStationNum",
            self.loop_body,
            "Calling WiFi.softAPgetStationNum() at ~1000Hz in loop() contends on Core 0 Wi-Fi mutex and starves DHCP.",
        )

    def test_wifi_persistent_disabled_before_mode_switch(self):
        idx_persist = self.setup_body.find("WiFi.persistent(false)")
        idx_mode = self.setup_body.find("WiFi.mode(")
        self.assertNotEqual(idx_persist, -1, "WiFi.persistent(false) missing in setup()!")
        self.assertLess(
            idx_persist,
            idx_mode,
            "WiFi.persistent(false) MUST run before WiFi.mode() to prevent SPI Flash CPU1 Interrupt WDT panics.",
        )


class TestBug02_SoftApBeaconAndDhcpIntegrity(unittest.TestCase):
    """[BUG-02] Guard against SoftAP 'SmartLamp-AI' RF beacon death & DHCP failures."""

    def setUp(self):
        self.main_cpp = read_src("src/main.cpp")
        self.setup_body = extract_function_body(self.main_cpp, r"void\s+setup\s*\(\s*\)")
        self.portal_h = read_src("src/network/captive_portal.h")
        self.clean_ap_body = extract_function_body(self.portal_h, r"void\s+ensure_clean_softap_dhcp\s*\(\s*\)")

    def test_boot_order_speaker_completes_before_wifi_rf_calibration(self):
        idx_voice = self.setup_body.find("play_boot_voice()")
        idx_wifi = self.setup_body.find("WiFi.softAP(")
        self.assertNotEqual(idx_voice, -1)
        self.assertNotEqual(idx_wifi, -1)
        self.assertLess(
            idx_voice,
            idx_wifi,
            "Speaker boot voice MUST finish on quiet rail BEFORE Wi-Fi init so 3W speaker spikes don't corrupt RF PHY!",
        )

    def test_softap_config_called_before_softap_start(self):
        self.assertLess(
            self.setup_body.find("WiFi.softAPConfig("),
            self.setup_body.find("WiFi.softAP("),
            "WiFi.softAPConfig() must precede WiFi.softAP() in setup().",
        )
        self.assertLess(
            self.clean_ap_body.find("WiFi.softAPConfig("),
            self.clean_ap_body.find("WiFi.softAP("),
            "WiFi.softAPConfig() must precede WiFi.softAP() in ensure_clean_softap_dhcp().",
        )

    def test_ensure_clean_softap_is_non_disruptive_on_arduino_esp32(self):
        # Switching WIFI_AP_STA -> WIFI_AP at runtime kills SoftAP beacons on arduino-esp32 v2.0.17!
        self.assertNotIn("WiFi.mode(WIFI_AP)", self.clean_ap_body)
        self.assertNotIn("softAPdisconnect", self.clean_ap_body)
        self.assertNotIn("esp_wifi_set_channel", self.clean_ap_body)
        self.assertNotIn("esp_wifi_set_bandwidth", self.clean_ap_body)
        self.assertIn("WIFI_MODE_AP", self.clean_ap_body)
        self.assertIn("esp_wifi_set_ps(WIFI_PS_NONE)", self.clean_ap_body)

    def test_wifi_rf_power_and_sleep_safety(self):
        self.assertIn("WiFi.setTxPower(WIFI_POWER_8_5dBm)", self.setup_body)
        self.assertIn("WiFi.setAutoReconnect(false)", self.setup_body)
        self.assertIn("esp_wifi_set_ps(WIFI_PS_NONE)", self.setup_body)
        self.assertIn("WiFi.setSleep(false)", self.setup_body)


class TestBug03_UniversalQrAndPersistentScreen(unittest.TestCase):
    """[BUG-03] Guard against .local QR failures & unwanted QR auto-close."""

    def setUp(self):
        self.oled_h = read_src("src/ui/oled_dashboard.h")
        self.portal_h = read_src("src/network/captive_portal.h")
        self.lighting_h = read_src("src/lighting_manager.h")
        self.main_cpp = read_src("src/main.cpp")

    def test_oled_qr_always_uses_universal_wifi_bitmap(self):
        qr_body = extract_function_body(self.oled_h, r"void\s+draw_wifi_qr_screen\s*\(\s*\)")
        self.assertIn("WIFI_QR_BITMAP", qr_body)
        self.assertNotIn(
            "LAN_URL_QR_BITMAP",
            qr_body,
            "OLED QR must stay universal SmartLamp-AI Wi-Fi QR (not .local mDNS QR that fails on mobile browsers).",
        )

    def test_captive_portal_smart_auto_routing(self):
        redir_body = extract_function_body(self.portal_h, r"void\s+handle_captive_portal_redirect\s*\(")
        self.assertIn("has_verified_home_wifi()", redir_body)
        self.assertIn("http://192.168.4.1/", redir_body)
        self.assertIn("http://192.168.4.1/wifi", redir_body)

    def test_qr_stays_persistent_until_single_click(self):
        # Must NOT have 60s QR auto-timeout in lighting_manager.h
        self.assertNotIn("m_qr_opened_ms", self.lighting_h)
        # Long press must ignore when QR screen is active
        long_press_body = extract_function_body(self.lighting_h, r"void\s+onButtonLongPress\s*\(\s*\)")
        self.assertIn("m_qr_active", long_press_body)
        # Main loop must NOT auto-close QR after update_wifi_reconnect_state()
        loop_body = extract_function_body(self.main_cpp, r"void\s+loop\s*\(\s*\)")
        self.assertNotIn("if (update_wifi_reconnect_state())", loop_body)


class TestBug04_OledBlackoutSelfHealAndWelcomeBoot(unittest.TestCase):
    """[BUG-04] Guard against OLED silent blackouts & erratic boot startup screens."""

    def setUp(self):
        self.oled_h = read_src("src/ui/oled_dashboard.h")
        self.main_cpp = read_src("src/main.cpp")

    def test_enforce_hardware_shield_restores_all_visual_registers_without_6hz_charge_pump_hammering(self):
        shield_body = extract_function_body(self.oled_h, r"void\s+enforce_hardware_shield\s*\(\s*\)")
        for token in (
            "0x23",                     # Kill Fade-Out / Blinking
            "SSD1306_SETDISPLAYCLOCKDIV",
            "0xF0",
            "SSD1306_SETPRECHARGE",
            "0xF1",
            "SSD1306_SETVCOMDETECT",
            "0x40",
            "SSD1306_SETCONTRAST",
            "0xCF",
            "s_oled_i2c_fault",
        ):
            self.assertIn(token, shield_body, f"Missing {token} inside enforce_hardware_shield()!")
        self.assertNotIn(
            "SSD1306_CHARGEPUMP",
            shield_body,
            "Do NOT hammer 0x8D charge pump inside enforce_hardware_shield() at 6Hz (use reengage_oled_charge_pump).",
        )

    def test_charge_pump_micro_pulse_self_heal_wired(self):
        cp_body = extract_function_body(self.oled_h, r"void\s+reengage_oled_charge_pump\s*\(\s*\)")
        self.assertIn("SSD1306_DISPLAYOFF", cp_body)
        self.assertIn("SSD1306_CHARGEPUMP", cp_body)
        self.assertIn("0x14", cp_body)
        self.assertIn("SSD1306_DISPLAYON", cp_body)

        flush_body = extract_function_body(self.oled_h, r"void\s+atomic_display_flush\s*\(")
        self.assertIn("reengage_oled_charge_pump()", flush_body)
        self.assertIn("reengage_oled_charge_pump()", self.main_cpp)

    def test_welcome_screen_wakes_early_and_holds_through_sensor_warmup(self):
        setup_body = extract_function_body(self.main_cpp, r"void\s+setup\s*\(\s*\)")
        idx_init = setup_body.find("init_oled_display()")
        idx_welcome = setup_body.find("show_boot_voice_screen()")
        idx_sensors = setup_body.find("sensors.begin(")
        idx_warmup = setup_body.find("1800")
        self.assertTrue(0 <= idx_init < idx_welcome < idx_sensors < idx_warmup)

    def test_zero_wipe_instant_screen_cut_saved_notice_and_45min_label(self):
        flush_body = extract_function_body(self.oled_h, r"void\s+atomic_display_flush\s*\(")
        self.assertIn("s_oled_shadow", flush_body)
        self.assertIn("screen_switched", flush_body)
        self.assertIn("instant_cut = screen_switched", flush_body)
        self.assertNotIn(
            "changed_count >= 4",
            flush_body,
            "NEVER trigger 0xAE blanking from dirty page count (causes continuous 1Hz black blinks on live telemetry updates!).",
        )
        self.assertIn("SSD1306_DISPLAYOFF", flush_body)
        self.assertIn("DA LUU CAI DAT", self.oled_h)
        self.assertIn("draw_saved_notice_screen()", self.oled_h)
        self.assertIn('display.print(F(" 45\'"))', self.oled_h)


class TestBug05_FalseAutoOnDarkArrivalReflex(unittest.TestCase):
    """[BUG-05] Guard against brief ToF dropouts auto-turning lamp ON after user turned it OFF."""

    def test_source_requires_60s_continuous_absence(self):
        reflex_h = read_src("src/core/offline_reflex.h")
        self.assertIn("m_absent_since_ms", reflex_h)
        self.assertIn(">= 60000", reflex_h)

    def test_brief_dropouts_never_auto_turn_on_lamp(self):
        sim = GoldenDarkArrivalReflexSim()
        # User is present, manually turns lamp OFF in dark room (8 lux)
        sim.update(now_ms=1000, curr_presence=True, ambient_lux=8.0)
        sim.brightness = 0

        # Brief 10s presence drop -> returns
        sim.update(now_ms=2000, curr_presence=False, ambient_lux=8.0)
        sim.update(now_ms=12000, curr_presence=True, ambient_lux=8.0)
        self.assertEqual(sim.brightness, 0, "10s dropout MUST NOT auto-turn lamp ON!")

        # Even 59s absence -> still below 60s threshold
        sim.update(now_ms=20000, curr_presence=False, ambient_lux=8.0)
        sim.update(now_ms=79000, curr_presence=True, ambient_lux=8.0)
        self.assertEqual(sim.brightness, 0, "59s absence MUST NOT auto-turn lamp ON!")

    def test_genuine_60s_absence_dark_arrival_turns_on_lamp(self):
        sim = GoldenDarkArrivalReflexSim()
        sim.update(now_ms=1000, curr_presence=True, ambient_lux=8.0)
        sim.brightness = 0
        sim.update(now_ms=2000, curr_presence=False, ambient_lux=8.0)
        # User returns after 65 seconds in dark room (8 lux)
        sim.update(now_ms=67000, curr_presence=True, ambient_lux=8.0)
        self.assertEqual(sim.brightness, 80)
        self.assertEqual(sim.auto_on_count, 1)


class TestBug06_Vl53l0xStuckAt60cmRecovery(unittest.TestCase):
    """[BUG-06] Guard against VL53L0X permanently stuck at 60.0 cm on 150ms init timeout."""

    def test_init_and_stage2_recovery_use_500ms_calibration_timeout(self):
        sensors_h = read_src("src/sensors_manager.h")
        begin_body = extract_function_body(sensors_h, r"void\s+begin\s*\(")
        rec_body = extract_function_body(sensors_h, r"bool\s+recoverTofStage2\s*\(\s*\)")
        self.assertIn("m_tof.setTimeout(500)", begin_body)
        self.assertGreaterEqual(
            rec_body.count("m_tof.setTimeout(500)"),
            2,
            "Both recovery attempts in recoverTofStage2() must use 500ms timeout for SPAD/VHV/Phase calibration.",
        )
        self.assertIn("m_tof_next_retry_ms = now + 5000", sensors_h)


class TestBug07_Vl53l0xFastNonBlockingHardwareStatusGate(unittest.TestCase):
    """[BUG-07] Guard against phantom 14..86..120cm jumps while keeping fast ~50-100ms response."""

    def test_source_locks_20hz_nonblocking_12byte_hardware_status_gate(self):
        sensors_h = read_src("src/sensors_manager.h")
        for token in (
            "m_tof.setSignalRateLimit(0.25f)",
            "m_tof.setMeasurementTimingBudget(50000)",
            "m_tof.startContinuous(0)",
            "m_tof.readReg(0x13)",
            "m_tof.readMulti(0x14, raw_buf, 12)",
            "(raw_buf[0] & 0x78) >> 3",
            "range_status == 11",
            "m_consecutive_valid < 2",
        ):
            self.assertIn(token, sensors_h, f"Missing VL53L0X guard '{token}' in src/sensors_manager.h!")
        self.assertNotIn(
            "readRangeContinuousMillimeters()",
            sensors_h,
            "Blocking Pololu readRangeContinuousMillimeters() spin loop must stay replaced by non-blocking 0x13 poll!",
        )

    def test_rejects_all_invalid_hardware_status_garbage_distances(self):
        sim = GoldenVL53L0XHardwareGateSim(initial_cm=120.0)
        sim.consecutive_8190 = 20

        # Reproduce exact failing garbage stream seen under 0.15 MCPS (status != 11 with random dist_mm)
        garbage_frames = [
            (140, 4), (313, 6), (498, 9), (535, 1), (448, 2),
            (700, 4), (842, 6), (862, 9), (525, 0), (337, 3),
            (505, 4), (8190, 4), (8191, 9),
        ]
        for dist_mm, status in garbage_frames * 4:
            cm = sim.feed_frame(dist_mm, status)
            self.assertAlmostEqual(
                cm,
                120.0,
                places=1,
                msg=f"Invalid hardware frame (mm={dist_mm}, status={status}) leaked into distance_cm={cm}!",
            )

    def test_blocks_single_stray_valid_photon_from_empty_desk(self):
        sim = GoldenVL53L0XHardwareGateSim(initial_cm=120.0)
        sim.consecutive_8190 = 20

        # 1 stray frame claiming status=11 surrounded by 8190 dropouts must NOT yank distance down
        self.assertAlmostEqual(sim.feed_frame(480, 11), 120.0, places=1)
        self.assertAlmostEqual(sim.feed_frame(8190, 4), 120.0, places=1)
        self.assertAlmostEqual(sim.feed_frame(620, 11), 120.0, places=1)
        self.assertAlmostEqual(sim.feed_frame(8191, 6), 120.0, places=1)

    def test_fast_100ms_reacquire_and_snappy_tracking_on_real_target(self):
        sim = GoldenVL53L0XHardwareGateSim(initial_cm=120.0)
        sim.consecutive_8190 = 20

        # 2 consecutive real hardware-valid frames (~100ms @ 20Hz) -> instant snap!
        sim.feed_frame(520, 11)
        cm = sim.feed_frame(522, 11)
        self.assertAlmostEqual(cm, 52.2, delta=0.5, msg="Real target should snap immediately within 2 frames (100ms)!")

        # Move hand quickly to 20cm -> median + 75/25 converges within 2-3 frames (~100-150ms)
        sim.feed_frame(200, 11)
        sim.feed_frame(200, 11)
        cm = sim.feed_frame(200, 11)
        self.assertLess(cm, 25.0, "Fast hand movement to 20cm must converge below 25cm within 150ms!")

    def test_fast_departure_and_min_range_close_touch(self):
        sim = GoldenVL53L0XHardwareGateSim(initial_cm=45.0)
        # Brief 5-frame dropout (0.25s) -> held cleanly
        for _ in range(5):
            self.assertAlmostEqual(sim.feed_frame(8190, 4), 45.0, places=1)
        # Real departure: frames 8..13 (~0.40s..0.65s) -> promptly reaches >115cm
        for _ in range(8):
            cm = sim.feed_frame(8190, 4)
        self.assertGreater(cm, 115.0, "Real departure must ramp cleanly to >115cm in ~0.65s (not 1.6s lag)!")

        # Close touch (status=8 Min Range Fail, 2 frames = ~100ms) -> 1.0cm
        sim.feed_frame(22, 8)
        cm = sim.feed_frame(20, 10)
        self.assertAlmostEqual(cm, 1.0, places=1)


class TestBug08_StudyTimerFalseResetToSanSang(unittest.TestCase):
    """[BUG-08] Guard against study timer resetting to 'San sang (cho)' while sitting at desk."""

    def test_source_uses_pir_aware_departure_timeouts(self):
        sensors_h = read_src("src/sensors_manager.h")
        self.assertIn("pir_quiet", sensors_h)
        self.assertIn("5000UL", sensors_h)
        self.assertIn("25000UL", sensors_h)

    def test_sitting_user_with_pir_active_survives_15s_tof_dropout(self):
        sim = GoldenPresenceFusionSim()
        # User arrives at t=1s
        sim.update(1000, pir_motion=True, distance_cm=50.0)
        self.assertTrue(sim.presence)

        # User studies for 120s
        for sec in range(2, 122):
            sim.update(sec * 1000, pir_motion=(sec % 3 == 0), distance_cm=52.0)
        self.assertEqual(sim.session_seconds(121000), 120)

        # ToF drops out to 120cm for 15 seconds while user still moves at desk (PIR=True)
        for sec in range(122, 137):
            sim.update(sec * 1000, pir_motion=True, distance_cm=120.0)
            self.assertTrue(
                sim.presence,
                f"Study timer falsely reset to 'San sang (cho)' at dropout second {sec - 121} while PIR was active!",
            )

        # ToF recovers -> session counter continuous at 136s (never reset to 0!)
        sim.update(137000, pir_motion=True, distance_cm=50.0)
        self.assertTrue(sim.presence)
        self.assertEqual(sim.session_seconds(137000), 136)

    def test_real_departure_with_pir_quiet_ends_in_5s(self):
        sim = GoldenPresenceFusionSim()
        sim.update(1000, pir_motion=True, distance_cm=50.0)
        self.assertTrue(sim.presence)

        # User stands up and leaves desk -> PIR goes quiet & ToF reads 120cm
        sim.update(2000, pir_motion=False, distance_cm=120.0)
        sim.update(6000, pir_motion=False, distance_cm=120.0)  # 4s empty -> still holding
        self.assertTrue(sim.presence)
        sim.update(7500, pir_motion=False, distance_cm=120.0)  # >=5s empty + PIR quiet >=5s -> departs!
        self.assertFalse(sim.presence)

    def test_empty_chair_with_background_room_motion_ends_at_25s(self):
        sim = GoldenPresenceFusionSim()
        sim.update(1000, pir_motion=True, distance_cm=50.0)
        self.assertTrue(sim.presence)

        # Chair empty (120cm) while roommate walks continuously in background (PIR=True)
        sim.update(2000, pir_motion=True, distance_cm=120.0)
        sim.update(25000, pir_motion=True, distance_cm=120.0)  # 23s -> still holding
        self.assertTrue(sim.presence)
        sim.update(27500, pir_motion=True, distance_cm=120.0)  # >=25s -> cleanly releases presence!
        self.assertFalse(sim.presence)


class TestBug09_CleanCommercialWebUiNoEmojisOrAiMarks(unittest.TestCase):
    """[BUG-09] Guard against emojis or 'AI' demo branding creeping back into Web UI."""

    def test_index_html_has_zero_emojis_and_zero_ai_branding(self):
        web_h = read_src("src/embedded_web_server.h")
        html = extract_raw_html(web_h, "INDEX_HTML")
        self.assertGreater(len(html), 500, "Failed to extract INDEX_HTML")
        self.assertEqual(find_emojis(html), set(), f"Found forbidden emojis in INDEX_HTML: {find_emojis(html)}")
        # Check for visible 'AI' branding tokens (ignoring SmartLamp-AI SSID if ever referenced)
        cleaned = html.replace("SmartLamp-AI", "")
        ai_hits = re.findall(r"\bAI\b", cleaned)
        self.assertEqual(ai_hits, [], f"Found forbidden 'AI' branding marks in INDEX_HTML: {ai_hits}")

    def test_captive_portal_html_has_zero_emojis_and_zero_ai_branding(self):
        portal_h = read_src("src/network/captive_portal.h")
        html = extract_raw_html(portal_h, "CAPTIVE_PORTAL_HTML")
        self.assertGreater(len(html), 500, "Failed to extract CAPTIVE_PORTAL_HTML")
        self.assertEqual(
            find_emojis(html),
            set(),
            f"Found forbidden emojis in CAPTIVE_PORTAL_HTML: {find_emojis(html)}",
        )
        cleaned = html.replace("SmartLamp-AI", "")
        ai_hits = re.findall(r"\bAI\b", cleaned)
        self.assertEqual(ai_hits, [], f"Found forbidden 'AI' branding marks in CAPTIVE_PORTAL_HTML: {ai_hits}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
