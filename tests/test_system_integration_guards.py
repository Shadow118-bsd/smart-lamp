"""
======================================================================================
  SMART DESK LAMP — SYSTEM INTEGRATION, PIN-CONFLICT & ANTI-INTERFERENCE GUARD SUITE
  Kiểm tra toàn cục mọi xung đột chân GPIO, bus I2C, ngoại vi (I2S/PWM/UDP),
  tài nguyên RTOS và các quy tắc chống nhiễu chéo giữa các module (Wi-Fi / Loa /
  Cảm biến / OLED SSD1306) sau MỖI lần chỉnh sửa hoặc thêm tính năng mới.
======================================================================================
"""

import os
import re
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")


def iter_src_files():
    """Yield (rel_path, full_path, content) for all C/C++/header files in src/."""
    for dirpath, _, filenames in os.walk(SRC_DIR):
        for fname in sorted(filenames):
            if fname.endswith((".h", ".hpp", ".c", ".cpp")):
                full_path = os.path.join(dirpath, fname)
                rel_path = os.path.relpath(full_path, ROOT_DIR).replace("\\", "/")
                with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                    yield rel_path, full_path, f.read()


def strip_c_comments(code: str) -> str:
    """Remove /* ... */ and // ... comments while preserving line breaks."""
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
    code = re.sub(r"//[^\n]*", "", code)
    return code


def extract_function_body(code: str, signature_regex: str) -> str:
    """Extract the brace-balanced body of a C/C++ function matching signature_regex."""
    m = re.search(signature_regex, code)
    if not m:
        return ""
    brace_start = code.find("{", m.end() - 1)
    if brace_start == -1:
        return ""
    depth = 0
    for i in range(brace_start, len(code)):
        ch = code[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return code[brace_start : i + 1]
    return code[brace_start:]


class TestGpioPinAndCircuitIntegrity(unittest.TestCase):
    """[1] Kiểm tra xung đột chân GPIO, chân hệ thống USB/Flash và chân Strapping ESP32-S3."""

    # Bản đồ chân phần cứng chuẩn đã khóa trong AGENTS.md & hardware_pins.h
    EXPECTED_LOCKED_PINS = {
        "PIN_I2C_SDA": 8,
        "PIN_I2C_SCL": 9,
        "PIN_I2S_BCLK": 10,
        "PIN_I2S_LRC": 11,
        "PIN_I2S_DIN": 12,
        "PIN_MIC_WS": 4,
        "PIN_MIC_SCK": 5,
        "PIN_MIC_SD": 6,
        "PIN_PIR_OUT": 7,
        "PIN_ROTARY_CLK": 2,
        "PIN_ROTARY_DT": 3,
        "PIN_ROTARY_SW": 43,
        "PIN_LED_WARM": 13,
        "PIN_LED_COOL": 1,
    }

    # Chân cấm tuyệt đối trên ESP32-S3 SuperMini:
    # - GPIO 19, 20: USB D- / D+ (Serial & Auto-Flash Zero-Button)
    # - GPIO 26..32: Internal SPI Flash (SPI0/SPI1)
    FORBIDDEN_SYSTEM_PINS = {19, 20, 26, 27, 28, 29, 30, 31, 32}

    # Chân Strapping của ESP32-S3: GPIO 0 (BOOT), 3, 45, 46
    # Cho phép duy nhất GPIO 3 làm INPUT_PULLUP cho Rotary DT
    STRAPPING_PINS_FORBIDDEN = {0, 45, 46}

    def _collect_all_pin_defines(self):
        """Parse all `#define PIN_* <int>` across src/ (handling #ifndef guards cleanly)."""
        pin_map = {}  # name -> set of (value, rel_path)
        define_re = re.compile(r"^\s*#define\s+(PIN_[A-Z0-9_]+)\s+(\d+)\b", re.MULTILINE)
        for rel_path, _, raw in iter_src_files():
            clean = strip_c_comments(raw)
            for m in define_re.finditer(clean):
                name = m.group(1)
                val = int(m.group(2))
                pin_map.setdefault(name, set()).add((val, rel_path))
        return pin_map

    def test_01_zero_duplicate_gpio_assignments(self):
        """Đảm bảo KHÔNG có 2 chức năng khác nhau dùng chung 1 chân GPIO trên toàn bộ src/."""
        pin_map = self._collect_all_pin_defines()
        self.assertTrue(len(pin_map) >= len(self.EXPECTED_LOCKED_PINS),
                        "Thiếu định nghĩa PIN_* trong src/")

        # 1. Mỗi tên macro PIN_* phải có đúng 1 giá trị nhất quán giữa các file
        resolved = {}
        for name, entries in pin_map.items():
            vals = {v for v, _ in entries}
            self.assertEqual(
                len(vals), 1,
                f"XUNG ĐỘT MACRO: {name} được định nghĩa với nhiều chân khác nhau: {entries}"
            )
            resolved[name] = next(iter(vals))

        # 2. Không có 2 macro PIN_* khác nhau trỏ tới cùng 1 số GPIO vật lý
        gpio_to_names = {}
        for name, gpio in resolved.items():
            gpio_to_names.setdefault(gpio, []).append(name)

        conflicts = {g: names for g, names in gpio_to_names.items() if len(names) > 1}
        self.assertEqual(
            conflicts, {},
            f"XUNG ĐỘT CHÂN GPIO VẬT LÝ: Nhiều chức năng dùng chung chân: {conflicts}"
        )

    def test_02_locked_hardware_pins_unchanged(self):
        """Đảm bảo toàn bộ 14 chân phần cứng đã kiểm chứng không bị đổi số ngoài ý muốn."""
        pin_map = self._collect_all_pin_defines()
        for pin_name, expected_gpio in self.EXPECTED_LOCKED_PINS.items():
            self.assertIn(pin_name, pin_map, f"Thiếu định nghĩa chân bắt buộc: {pin_name}")
            actual_vals = {v for v, _ in pin_map[pin_name]}
            self.assertEqual(
                actual_vals, {expected_gpio},
                f"SAI CHÂN KHÓA: {pin_name} phải là GPIO {expected_gpio}, nhưng đang là {actual_vals}"
            )

    def test_03_no_usb_flash_or_strapping_pin_conflicts(self):
        """Cấm gán chức năng vào chân USB (19/20), Flash nội (26..32) hoặc Strapping nguy hiểm (0/45/46)."""
        pin_map = self._collect_all_pin_defines()
        for name, entries in pin_map.items():
            for gpio, rel_path in entries:
                self.assertNotIn(
                    gpio, self.FORBIDDEN_SYSTEM_PINS,
                    f"NGUY HIỂM: {name} (GPIO {gpio} trong {rel_path}) đụng chân USB/SPI Flash nội ESP32-S3!"
                )
                self.assertNotIn(
                    gpio, self.STRAPPING_PINS_FORBIDDEN,
                    f"NGUY HIỂM: {name} (GPIO {gpio} trong {rel_path}) đụng chân Strapping Boot ESP32-S3!"
                )

    def test_04_no_unauthorized_raw_gpio_hijack_on_locked_buses(self):
        """
        Cấm các module mới gọi pinMode()/digitalWrite() bằng số chân cứng lên bus I2C (8,9),
        I2S Loa (10,11,12), I2S Mic (4,5,6) hoặc PIR (7) ngoài module chủ quản.
        """
        locked_bus_gpios = {4, 5, 6, 7, 8, 9, 10, 11, 12}
        raw_gpio_re = re.compile(r"\b(?:pinMode|digitalWrite|analogWrite|ledcAttachPin)\s*\(\s*(\d+)\s*,")
        for rel_path, _, raw in iter_src_files():
            clean = strip_c_comments(raw)
            for m in raw_gpio_re.finditer(clean):
                gpio = int(m.group(1))
                self.assertNotIn(
                    gpio, locked_bus_gpios,
                    f"XUNG ĐỘT BUS: {rel_path} gọi trực tiếp GPIO {gpio} (thuộc bus I2C/I2S/PIR đã khóa)!"
                )


class TestI2CBusAndOledAntiInterference(unittest.TestCase):
    """[2] Kiểm tra xung đột Bus I2C và toàn bộ rào chắn chống nhiễu cho màn OLED SSD1306."""

    def test_01_i2c_addresses_are_unique_and_non_overlapping(self):
        """Đảm bảo 5 thiết bị trên bus I2C dùng địa chỉ riêng biệt, không đè nhau."""
        # VL53L0X=0x29, SSD1306=0x3C/0x3D, BME280=0x76/0x77, BH1750=0x23, INA219=0x40..0x4F
        device_addrs = {
            "VL53L0X": {0x29},
            "BH1750": {0x23},
            "SSD1306_OLED": {0x3C, 0x3D},
            "INA219_POWER": set(range(0x40, 0x50)),
            "BME280_ENV": {0x76, 0x77},
        }
        seen = {}
        for dev, addrs in device_addrs.items():
            for a in addrs:
                self.assertNotIn(
                    a, seen,
                    f"XUNG ĐỘT ĐỊA CHỈ I2C 0x{a:02X} giữa {dev} và {seen.get(a)}"
                )
                seen[a] = dev

    def test_02_i2c_clock_strictly_100khz_everywhere(self):
        """Cấm tuyệt đối tốc độ I2C 400kHz ở BẤT KỲ file nào trong src/ (gây lỗi VL53L0X & OLED)."""
        for rel_path, _, raw in iter_src_files():
            clean = strip_c_comments(raw)
            self.assertNotRegex(
                clean, r"setClock\s*\(\s*400000\s*\)",
                f"LỖI NHIỄU I2C: {rel_path} ép xung I2C lên 400kHz! Phải khóa cứng 100kHz."
            )
            self.assertNotRegex(
                clean, r"Wire\.begin\s*\([^)]*400000",
                f"LỖI NHIỄU I2C: {rel_path} gọi Wire.begin với 400kHz!"
            )

    def test_03_single_wire_begin_in_main_only(self):
        """
        Chỉ được phép gọi Wire.begin(...) DUY NHẤT ở src/main.cpp.
        Module con gọi lại Wire.begin() sẽ reset bus và làm treo VL53L0X / lệch màn OLED!
        """
        wire_begin_files = []
        for rel_path, _, raw in iter_src_files():
            clean = strip_c_comments(raw)
            if re.search(r"\bWire\.begin\s*\(", clean):
                wire_begin_files.append(rel_path)

        self.assertEqual(
            wire_begin_files, ["src/main.cpp"],
            f"XUNG ĐỘT KHỞI TẠO I2C: Wire.begin() bị gọi ở ngoài src/main.cpp: {wire_begin_files}"
        )

    def test_04_forbid_adafruit_display_flush_everywhere(self):
        """
        CẤM TUYỆT ĐỐI gọi display.display() ở bất kỳ file nào trong src/!
        Adafruit_SSD1306::display() gửi 0x21 [STOP] 0x00 [STOP] 0x7F [STOP] gây nhảy dòng OLED.
        Bắt buộc phải dùng atomic_display_flush() ở chế độ Page Addressing Mode (0x20 0x02).
        """
        for rel_path, _, raw in iter_src_files():
            clean = strip_c_comments(raw)
            self.assertNotRegex(
                clean, r"\bdisplay\.display\s*\(\s*\)",
                f"LỖI OLED NGHIÊM TRỌNG: Phát hiện 'display.display()' trong {rel_path}! Phải dùng atomic_display_flush()."
            )

    def test_05_atomic_oled_shield_and_page_mode_intact(self):
        """Xác nhận oled_dashboard.h giữ nguyên atomic_display_flush() và enforce_hardware_shield()."""
        oled_path = os.path.join(SRC_DIR, "ui", "oled_dashboard.h")
        with open(oled_path, "r", encoding="utf-8", errors="ignore") as f:
            content = strip_c_comments(f.read())

        self.assertIn("atomic_display_flush", content, "Thiếu atomic_display_flush() trong oled_dashboard.h")
        self.assertIn("enforce_hardware_shield", content, "Thiếu enforce_hardware_shield() trong oled_dashboard.h")
        # Đảm bảo display.begin truyền reset=false, periphBegin=false để không reset bus I2C chung
        self.assertRegex(
            content, r"display\.begin\s*\(\s*SSD1306_SWITCHCAPVCC\s*,\s*OLED_I2C_ADDR\s*,\s*false\s*,\s*false\s*\)",
            "display.begin() phải truyền reset=false, periphBegin=false để bảo vệ bus I2C chung!"
        )
        # Cấm tách lệnh 2-byte SSD1306 qua ssd1306_command() rời rạc
        self.assertNotRegex(
            content, r"ssd1306_command\s*\(\s*0x(?:D3|DA|A8)\b",
            "KHÔNG ĐƯỢC gửi lệnh 2-byte (0xD3/0xDA/0xA8) qua ssd1306_command() rời rạc!"
        )


class TestPowerRailAndCrossModuleInterference(unittest.TestCase):
    """[3] Kiểm tra nhiễu nguồn 3.3V/5V, EMI RF Wi-Fi, Loa 3W và Watchdog ảnh hưởng sang OLED/Cảm biến."""

    def test_01_wifi_tx_power_and_no_auto_reconnect_locked(self):
        """
        Wi-Fi TX mặc định 19.5dBm + autoReconnect gây xung 400mA mỗi 4s làm sập áp 3.3V và lỗi OLED/I2C.
        Bắt buộc giữ WIFI_POWER_8_5dBm và WiFi.setAutoReconnect(false) trong src/main.cpp.
        """
        main_path = os.path.join(SRC_DIR, "main.cpp")
        with open(main_path, "r", encoding="utf-8", errors="ignore") as f:
            content = strip_c_comments(f.read())

        self.assertIn(
            "WiFi.setTxPower(WIFI_POWER_8_5dBm)", content,
            "LỖI NHIỄU NGUỒN RF: Thiếu WiFi.setTxPower(WIFI_POWER_8_5dBm) trong src/main.cpp!"
        )
        self.assertIn(
            "WiFi.setAutoReconnect(false)", content,
            "LỖI TREO QUÉT WI-FI 4s: Thiếu WiFi.setAutoReconnect(false) trong src/main.cpp!"
        )

    def test_02_no_i2s_portmax_delay_watchdog_crash(self):
        """Cấm dùng portMAX_DELAY trong i2s_write() vì có thể gây treo Watchdog (TG0WDT_SYS_RST)."""
        for rel_path, _, raw in iter_src_files():
            clean = strip_c_comments(raw)
            self.assertNotRegex(
                clean, r"i2s_write\s*\([^;]*portMAX_DELAY",
                f"NGUY CƠ WATCHDOG RESET: Phát hiện i2s_write(..., portMAX_DELAY) trong {rel_path}!"
            )

    def test_03_speaker_alert_amplitudes_within_breadboard_safe_limit(self):
        """
        Kiểm tra âm lượng còi cảnh báo tư thế (<=0.08) & quá giờ (<=0.15) và gọi enforce_hardware_shield()
        ngay sau khi phát loa để chống sụt áp làm lệch OLED.
        """
        reflex_path = os.path.join(SRC_DIR, "core", "offline_reflex.h")
        with open(reflex_path, "r", encoding="utf-8", errors="ignore") as f:
            content = strip_c_comments(f.read())

        hunch_body = extract_function_body(content, r"void\s+triggerHunchAlert\s*\(\s*\)")
        self.assertTrue(hunch_body, "Không tìm thấy triggerHunchAlert() trong offline_reflex.h")
        self.assertIn(
            "enforce_hardware_shield()", hunch_body,
            "triggerHunchAlert() bắt buộc phải gọi enforce_hardware_shield() sau khi phát loa!"
        )
        for m in re.finditer(r"play_tone\s*\([^,]+,[^,]+,\s*([0-9.]+)f?\s*\)", hunch_body):
            amp = float(m.group(1))
            self.assertLessEqual(
                amp, 0.08,
                f"Âm lượng cảnh báo cúi sát ({amp}) vượt ngưỡng an toàn nguồn 0.08 -> có thể gây nhiễu OLED!"
            )

        overdue_body = extract_function_body(content, r"void\s+triggerOverdueAlert\s*\(\s*\)")
        self.assertTrue(overdue_body, "Không tìm thấy triggerOverdueAlert() trong offline_reflex.h")
        self.assertIn(
            "enforce_hardware_shield()", overdue_body,
            "triggerOverdueAlert() bắt buộc phải gọi enforce_hardware_shield() sau khi phát loa!"
        )
        for m in re.finditer(r"play_tone\s*\([^,]+,[^,]+,\s*([0-9.]+)f?\s*\)", overdue_body):
            amp = float(m.group(1))
            self.assertLessEqual(
                amp, 0.15,
                f"Âm lượng cảnh báo quá giờ ({amp}) vượt ngưỡng an toàn nguồn 0.15!"
            )

    def test_04_zero_button_flash_safety_guard(self):
        """Cấm ghi RTC_CNTL_FORCE_DOWNLOAD_BOOT trên ESP32-S3 (gây ROM IllegalInstruction crash loop)."""
        for rel_path, _, raw in iter_src_files():
            clean = strip_c_comments(raw)
            self.assertNotIn(
                "RTC_CNTL_FORCE_DOWNLOAD_BOOT", clean,
                f"LỖI BOOTLOADER CRASH: Không được dùng RTC_CNTL_FORCE_DOWNLOAD_BOOT trong {rel_path}!"
            )


class TestPeripheralAndRtosResourceSeparation(unittest.TestCase):
    """[4] Kiểm tra tách biệt phần cứng I2S, PWM LEDC, UDP Port và chống nghẽn vòng lặp loop()."""

    def test_01_i2s_ports_strictly_separated_mic_vs_speaker(self):
        """Micro INMP441 phải nằm trên I2S_NUM_0, Loa MAX98357A phải nằm trên I2S_NUM_1."""
        audio_path = os.path.join(SRC_DIR, "audio", "audio_subsystem.h")
        with open(audio_path, "r", encoding="utf-8", errors="ignore") as f:
            content = strip_c_comments(f.read())

        spk_body = extract_function_body(content, r"inline\s+void\s+init_i2s_speaker\s*\(\s*\)")
        mic_body = extract_function_body(content, r"inline\s+void\s+init_i2s_microphone\s*\(\s*\)")

        self.assertIn("I2S_NUM_1", spk_body, "Loa MAX98357A phải gắn I2S_NUM_1")
        self.assertNotIn("I2S_NUM_0", spk_body, "Loa MAX98357A không được đụng I2S_NUM_0 của Micro")
        self.assertIn("I2S_NUM_0", mic_body, "Micro INMP441 phải gắn I2S_NUM_0")
        self.assertNotIn("I2S_NUM_1", mic_body, "Micro INMP441 không được đụng I2S_NUM_1 của Loa")

    def test_02_pwm_channels_and_udp_ports_distinct(self):
        """Kênh PWM Warm/Cool và các cổng UDP (Audio/Telemetry/Speaker) không được trùng nhau."""
        pins_path = os.path.join(SRC_DIR, "config", "hardware_pins.h")
        with open(pins_path, "r", encoding="utf-8", errors="ignore") as f:
            content = strip_c_comments(f.read())

        def get_def(name):
            m = re.search(rf"#define\s+{name}\s+(\d+)", content)
            self.assertIsNotNone(m, f"Thiếu #define {name} trong hardware_pins.h")
            return int(m.group(1))

        ch_warm = get_def("PWM_CH_WARM")
        ch_cool = get_def("PWM_CH_COOL")
        self.assertNotEqual(ch_warm, ch_cool, "XUNG ĐỘT PWM: PWM_CH_WARM và PWM_CH_COOL trùng kênh!")

        pwm_freq = get_def("PWM_FREQ")
        self.assertGreaterEqual(pwm_freq, 20000, "PWM_FREQ phải >= 20000 Hz theo AGENTS.md để tránh rít micro INMP441!")

        udp_ports = [get_def("UDP_AUDIO_PORT"), get_def("UDP_TELEMETRY_PORT"), get_def("UDP_SPEAKER_PORT")]
        self.assertEqual(len(set(udp_ports)), 3, f"XUNG ĐỘT UDP PORT: {udp_ports}")

    def test_03_no_blocking_long_delay_inside_main_loop(self):
        """
        Cấm gọi delay(>50ms) trực tiếp trong loop() của src/main.cpp.
        delay() dài trong loop() sẽ làm giật Rotary Encoder, trễ cảm biến và treo Web Server.
        """
        main_path = os.path.join(SRC_DIR, "main.cpp")
        with open(main_path, "r", encoding="utf-8", errors="ignore") as f:
            content = strip_c_comments(f.read())

        loop_body = extract_function_body(content, r"void\s+loop\s*\(\s*\)")
        self.assertTrue(loop_body, "Không tìm thấy hàm loop() trong src/main.cpp")

        for m in re.finditer(r"\bdelay\s*\(\s*(\d+)\s*\)", loop_body):
            ms = int(m.group(1))
            self.assertLessEqual(
                ms, 50,
                f"NGHẼN VÒNG LẶP: Phát hiện delay({ms}) trực tiếp trong loop() -> sẽ làm đơ Rotary/OLED/Web!"
            )

    def test_04_mic_task_core_priority_and_yield_preserved(self):
        """Đảm bảo mic_stream_task chạy Core 1, Priority 1 và giữ vTaskDelay(pdMS_TO_TICKS(4))."""
        main_path = os.path.join(SRC_DIR, "main.cpp")
        with open(main_path, "r", encoding="utf-8", errors="ignore") as f:
            main_code = strip_c_comments(f.read())

        # xTaskCreatePinnedToCore(mic_stream_task, "mic_stream", 4096, NULL, 1, NULL, 1);
        self.assertRegex(
            main_code,
            r"xTaskCreatePinnedToCore\s*\(\s*mic_stream_task\s*,\s*\"mic_stream\"\s*,\s*\d+\s*,\s*NULL\s*,\s*1\s*,\s*NULL\s*,\s*1\s*\)",
            "mic_stream_task phải giữ Priority 1 trên Core 1 để không chiếm hết CPU của loop() & OLED!"
        )

        audio_path = os.path.join(SRC_DIR, "audio", "audio_subsystem.h")
        with open(audio_path, "r", encoding="utf-8", errors="ignore") as f:
            audio_code = strip_c_comments(f.read())

        self.assertIn(
            "vTaskDelay(pdMS_TO_TICKS(4))", audio_code,
            "Thiếu vTaskDelay(pdMS_TO_TICKS(4)) trong mic_stream_task!"
        )

    def test_18_teamwide_power_flash_brightness_and_server_guards(self):
        """Khóa các lỗi thực tế đã sửa để thành viên khác không vô tình làm tái phát."""
        # 1. PowerManager: không được ghi NVS khẩn cấp ở mức áp >= 4.30V (gây mòn Flash 720 lần/giờ)
        pwr_path = os.path.join(SRC_DIR, "power_manager.h")
        with open(pwr_path, "r", encoding="utf-8", errors="ignore") as f:
            pwr_code = strip_c_comments(f.read())
        self.assertIn(
            "bus_voltage_v <= 4.25f", pwr_code,
            "CẢNH BÁO: Ngưỡng lưu NVS khẩn cấp phải <= 4.25f để tránh mòn Flash ESP32 khi chạy pin!"
        )
        self.assertIn(
            "V_THRESH_MODULE_CHARGE = 4.48f", pwr_code,
            "CẢNH BÁO: Không tự ý nâng V_THRESH_MODULE_CHARGE lên 4.73f (sẽ nhận nhầm chạy pin thành đang sạc)!"
        )

        # 2. main.cpp: capBrightness(0/20) phải chạy SAU offline_reflex.update()
        main_path = os.path.join(SRC_DIR, "main.cpp")
        with open(main_path, "r", encoding="utf-8", errors="ignore") as f:
            main_code = strip_c_comments(f.read())
        idx_reflex = main_code.find("offline_reflex.update(")
        idx_cap = main_code.find("lighting.capBrightness(")
        self.assertGreater(idx_reflex, -1)
        self.assertGreater(
            idx_cap, idx_reflex,
            "CẢNH BÁO: lighting.capBrightness() phải đặt SAU offline_reflex.update() để bảo vệ pin yếu!"
        )

        # 3. lighting_manager.h: khôi phục đúng độ sáng > 0% (không ép < 40% lên 80%)
        light_path = os.path.join(SRC_DIR, "lighting_manager.h")
        with open(light_path, "r", encoding="utf-8", errors="ignore") as f:
            light_code = strip_c_comments(f.read())
        self.assertIn(
            "(m_saved_brightness > 0)", light_code,
            "CẢNH BÁO: Phải giữ (m_saved_brightness > 0) để không làm mất mức sáng 10%/35% khi bật lại đèn!"
        )

        # 4. server/app.py: phải dùng ThreadingHTTPServer (tránh nghẽn /api/tts_pcm làm tịt loa)
        srv_path = os.path.join(os.path.dirname(SRC_DIR), "server", "app.py")
        with open(srv_path, "r", encoding="utf-8", errors="ignore") as f:
            srv_code = f.read()
        self.assertIn(
            "ThreadingHTTPServer", srv_code,
            "CẢNH BÁO: server/app.py phải dùng ThreadingHTTPServer để không bị nghẽn âm thanh loa!"
        )

    def test_19_tinyml_noise_rejection_and_battery_wifi_isolation(self):
        """Khóa ngưỡng chống nhận nhầm tiếng ồn và chống sụt áp pin cho TinyML Offline."""
        tinyml_path = os.path.join(SRC_DIR, "audio", "tinyml_voice.h")
        with open(tinyml_path, "r", encoding="utf-8", errors="ignore") as f:
            tinyml_code = strip_c_comments(f.read())

        self.assertIn(
            "g_mic_last_peak >= 750", tinyml_code,
            "CẢNH BÁO: TinyML phải giữ ngưỡng g_mic_last_peak >= 750 để tiếng ồn phòng (230-450) không tự bật/tắt đèn!"
        )
        self.assertIn(
            "best_val < 0.78f", tinyml_code,
            "CẢNH BÁO: TinyML phải giữ ngưỡng tin cậy >= 0.78f trước khi thực thi lệnh!"
        )
        self.assertIn('"noise"', tinyml_code)
        self.assertIn('"unknown"', tinyml_code)
        self.assertIn(
            "s_tinyml_active_hits >= 5", tinyml_code,
            "CẢNH BÁO: TinyML phải giữ bộ đếm tiếng nói liên tục (s_tinyml_active_hits >= 5) để chặn tiếng bóc bịch bánh/lách tách!"
        )
        self.assertIn(
            "best_val - second_val < 0.40f", tinyml_code,
            "CẢNH BÁO: TinyML phải giữ kiểm tra margin >= 0.40f để không lẫn tạp âm!"
        )
        self.assertIn(
            "memset(s_tinyml_ring, 0", tinyml_code,
            "CẢNH BÁO: Phải xóa sạch s_tinyml_ring sau mỗi lệnh để tránh lẫn âm sang lệnh tiếp theo!"
        )

        main_path = os.path.join(SRC_DIR, "main.cpp")
        with open(main_path, "r", encoding="utf-8", errors="ignore") as f:
            main_code = strip_c_comments(f.read())
        self.assertIn(
            "!lighting.isQrScreenActive()", main_code,
            "CẢNH BÁO: Phải tạm dừng TinyML khi đang mở màn hình QR!"
        )
        self.assertIn(
            "(power.isDirectDc() || power.isCharging())", main_code,
            "CẢNH BÁO: Không được chạy chồng TinyML + Wi-Fi khi đang dùng nguồn pin thuần (chỉ cho phép khi cắm nguồn ngoài isDirectDc/isCharging)!"
        )

    def test_20_adaptive_mic_vad_wifi_11bg_and_stt_preemphasis_guards(self):
        """Khóa bộ lọc VAD thích nghi chống tràn ENOMEM (12), Wi-Fi 802.11b/g + GOT_IP, TCP loa trọn câu & pre-emphasis 0.35."""
        audio_path = os.path.join(SRC_DIR, "audio", "audio_subsystem.h")
        with open(audio_path, "r", encoding="utf-8", errors="ignore") as f:
            audio_code = strip_c_comments(f.read())

        self.assertIn(
            "dyn_peak_thresh", audio_code,
            "CẢNH BÁO: mic_stream_task() phải dùng Adaptive Noise-Floor VAD (dyn_peak_thresh), không dùng ngưỡng cố định 320 dễ tràn ENOMEM khi phòng ồn!"
        )
        self.assertIn(
            "s_noise_peak * 1.55f), 380, 520)", audio_code,
            "CẢNH BÁO: Ngưỡng Adaptive VAD phải khóa trong (s_noise_peak * 1.55f, 380..520) để vừa chặn ồn nền ~330 vừa không khóa giọng nói!"
        )
        self.assertRegex(
            audio_code, r"s_noise_mae\s*\*\s*1\.55f\),\s*52,\s*85\)",
            "CẢNH BÁO: Ngưỡng MAE Adaptive VAD phải khóa trong (s_noise_mae * 1.55f, 52..85)!"
        )
        self.assertIn(
            "else if (max_peak < 380)", audio_code,
            "CẢNH BÁO: Chỉ được cập nhật nền ồn khi max_peak < 380 (tránh học nhầm giọng nói thành tiếng ồn làm tự khóa mic)!"
        )
        self.assertIn(
            "s_enomem_streak >= 8", audio_code,
            "CẢNH BÁO: Phải giữ cơ chế tự phục hồi [NET_HEAL] (s_enomem_streak >= 8) xả bộ đệm & rebind udp_audio!"
        )
        self.assertNotIn(
            "softap_busy", audio_code,
            "CẢNH BÁO: Không được tắt mic theo WiFi.softAPgetStationNum() > 0 (điện thoại dính SoftAP sẽ làm tắt mic ngầm); dùng lighting.isQrScreenActive()!"
        )
        self.assertIn(
            "lighting.isQrScreenActive()", audio_code,
            "CẢNH BÁO: Chỉ tạm dừng UDP mic khi đang mở màn hình QR (lighting.isQrScreenActive())!"
        )
        self.assertIn(
            "disc_ms", audio_code,
            "CẢNH BÁO: stream_audio_from_http_tcp() phải chờ rút sạch buffer sau !client.connected() để loa không bị cắt sau 1-2 chữ!"
        )

        main_path = os.path.join(SRC_DIR, "main.cpp")
        with open(main_path, "r", encoding="utf-8", errors="ignore") as f:
            main_code = strip_c_comments(f.read())
        self.assertIn(
            "setCpuFrequencyMhz(80)", main_code,
            "CẢNH BÁO: Phải giữ setCpuFrequencyMhz(80) để giảm nhiệt lõi ESP32-S3 SuperMini (75°C -> ~67°C), tránh trôi tần số RF gây ENOMEM!"
        )
        self.assertIn(
            "ARDUINO_EVENT_WIFI_STA_GOT_IP", main_code,
            "CẢNH BÁO: Phải khóa lại WiFi.setSleep(false) + WIFI_PS_NONE + 8.5dBm trong ARDUINO_EVENT_WIFI_STA_GOT_IP!"
        )
        self.assertIn(
            "WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G", main_code,
            "CẢNH BÁO: Phải giữ chuẩn 802.11b/g trên WIFI_IF_STA để tránh nghẽn 11n MCS7 gây treo ping 3400ms!"
        )

        app_path = os.path.join(ROOT_DIR, "server", "app.py")
        with open(app_path, "r", encoding="utf-8", errors="ignore") as f:
            app_code = f.read()
        self.assertIn(
            "0.35 * arr[:-1]", app_code,
            "CẢNH BÁO: Không được tăng pre-emphasis quá 0.35 (0.65 làm méo tiếng Google STT thành 'đèn led')!"
        )
        self.assertNotIn(
            "0.65 * arr[:-1]", app_code,
            "CẢNH BÁO: Phát hiện pre-emphasis 0.65 gây méo tiếng STT trong server/app.py!"
        )


if __name__ == "__main__":
    unittest.main()
