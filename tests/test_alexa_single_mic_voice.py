"""
======================================================================================
  SMART DESK LAMP — SINGLE-MIC INMP441 & ALEXA-STYLE OFFLINE VOICE GUARD SUITE (SUITE 14)
  Verifies:
    1. Offline Wi-Fi error voice prompt ('Lỗi kết nối Wi-Fi') stored in Flash PROGMEM
    2. Unlimited chunked UDP/Serial I2S playback (no 1-second 32KB cap) & echo self-mute
    3. Alexa-style Wi-Fi disconnect reflex (5s drop / 10s boot debounce, 2x ONCE, QR suppress)
    4. Embedded Web UI uses ONLY onboard INMP441 mic (zero browser/phone mic APIs) +
       includes Assistant Reply card & flat-when-silent visualizer
    5. PC Server (server/app.py) captures exclusively UDP 12345 INMP441 audio (no laptop mic),
       parses Vietnamese lighting/sensor commands, and gates silent visualizer frames to 0.0
======================================================================================
"""

import importlib.util
import os
import re
import struct
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def read_file(rel_path: str) -> str:
    with open(os.path.join(PROJECT_ROOT, rel_path), "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def load_server_app():
    spec = importlib.util.spec_from_file_location("smart_lamp_server_app", os.path.join(PROJECT_ROOT, "server", "app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class WifiDisconnectAlertSim:
    """Mirrors OfflineReflexEngine::updateWifiDisconnectAlert() in src/core/offline_reflex.h."""

    def __init__(self, connected_at_boot: bool = True):
        self.wifi_ever_connected = connected_at_boot
        self.wifi_down_since_ms = 0 if connected_at_boot else 1
        self.wifi_err_announced = False
        self.alert_bursts = 0
        self.reconnect_chimes = 0

    def update(self, now_ms: int, wifi_down: bool, suppress_alert: bool = False):
        if suppress_alert:
            self.wifi_down_since_ms = 0
            return

        if not wifi_down:
            self.wifi_ever_connected = True
            self.wifi_down_since_ms = 0
            if self.wifi_err_announced:
                self.wifi_err_announced = False
                self.reconnect_chimes += 1
            return

        if self.wifi_down_since_ms == 0:
            self.wifi_down_since_ms = now_ms

        debounce_ms = 5000 if self.wifi_ever_connected else 10000
        if not self.wifi_err_announced and (now_ms - self.wifi_down_since_ms >= debounce_ms):
            self.wifi_err_announced = True
            self.alert_bursts += 1


class TestWifiErrorVoiceProgmem(unittest.TestCase):
    def test_progmem_header_format_and_budget(self):
        src = read_file("src/wifi_error_voice_data.h")
        self.assertIn("#define WIFI_ERR_VOICE_SAMPLE_RATE 16000", src)
        m_cnt = re.search(r"#define\s+WIFI_ERR_VOICE_SAMPLE_COUNT\s+(\d+)", src)
        self.assertIsNotNone(m_cnt, "Missing WIFI_ERR_VOICE_SAMPLE_COUNT")
        cnt = int(m_cnt.group(1))
        self.assertGreater(cnt, 8000, "Audio prompt too short (<0.5s)")
        self.assertLess(cnt, 48000, "Audio prompt too large (>3.0s) for Flash budget")
        self.assertRegex(
            src,
            r"const\s+int16_t\s+wifi_err_voice_pcm\s*\[WIFI_ERR_VOICE_SAMPLE_COUNT\]\s*PROGMEM",
            "wifi_err_voice_pcm MUST reside in Flash PROGMEM (0 bytes DRAM)!",
        )


class TestEsp32ChunkedAudioAndEchoMute(unittest.TestCase):
    def setUp(self):
        self.audio_h = read_file("src/audio/audio_subsystem.h")
        self.reflex_h = read_file("src/core/offline_reflex.h")

    def test_unlimited_chunked_udp_streaming_without_1s_truncation(self):
        self.assertIn("write_mono_pcm_chunk_to_i2s", self.audio_h)
        # Ensure old 1-second truncation line is gone from stream_audio_from_udp
        self.assertNotIn("uint32_t to_receive = min(total_bytes, (uint32_t)VOICE_RAM_BUFFER_MAX)", self.audio_h)
        self.assertIn("VOICE_PREBUFFER_BYTES", self.audio_h)

    def test_speaker_echo_self_mute_and_user_mute_guards(self):
        self.assertIn("g_speaker_playing", self.audio_h)
        self.assertIn("g_mic_mute_until_ms", self.audio_h)
        self.assertIn("g_mic_user_muted", self.audio_h)
        self.assertIn("play_wifi_error_voice", self.audio_h)
        self.assertIn("enforce_hardware_shield()", self.audio_h)

    def test_esp32s3_i2s_gdma_lockup_and_mck_pin_guards(self):
        # Must explicitly set .mck_io_num = I2S_PIN_NO_CHANGE (prevents GPIO 0 MCLK hijack)
        self.assertGreaterEqual(
            self.audio_h.count(".mck_io_num = I2S_PIN_NO_CHANGE"),
            3,
            "All I2S pin configs (speaker & mic) must explicitly set .mck_io_num = I2S_PIN_NO_CHANGE!",
        )
        # Must NOT use buggy ESP-IDF 4.4 ESP32-S3 i2s_stop(I2S_NUM_1) -> use clean install/uninstall lifecycle
        self.assertNotIn(
            "i2s_stop(I2S_NUM_1)",
            self.audio_h,
            "Avoid i2s_stop(I2S_NUM_1) on ESP32-S3 IDF 4.4 (causes intermittent GDMA silent lockup)!",
        )
        self.assertIn("speaker_acquire()", self.audio_h)
        self.assertIn("speaker_release(", self.audio_h)
        self.assertIn("speaker_write_silence_ms(48)", self.audio_h)
        # Ensure pop-free DMA zeroing precedes i2s_set_pin() and tail silence >= 128ms (> 96ms ring)
        self.assertIn("max((uint32_t)128, tail_silence_ms)", self.audio_h)
        idx_zero = self.audio_h.find("i2s_zero_dma_buffer(I2S_NUM_1);")
        idx_pin = self.audio_h.find("i2s_set_pin(I2S_NUM_1, &pin_config);")
        self.assertNotEqual(idx_zero, -1)
        self.assertNotEqual(idx_pin, -1)
        self.assertLess(idx_zero, idx_pin, "i2s_zero_dma_buffer() MUST run before i2s_set_pin() to prevent startup click!")

    def test_offline_reflex_contains_wifi_disconnect_alert(self):
        self.assertIn("updateWifiDisconnectAlert", self.reflex_h)
        self.assertIn("play_wifi_error_voice(2)", self.reflex_h)
        self.assertIn("5000UL", self.reflex_h)
        self.assertIn("10000UL", self.reflex_h)

    def test_anti_sag_voice_dsp_prevents_uvlo_and_clipping(self):
        # Verify HPF + 4:1 soft-knee limiter exists and ceilings stay safely below MAX98357A breadboard UVLO
        self.assertIn("struct SpeakerVoiceDsp", self.audio_h)
        self.assertIn("VOICE_SOFT_LIMIT_KNEE", self.audio_h)
        self.assertIn("VOICE_SOFT_LIMIT_CEIL", self.audio_h)

        m_ceil = re.search(r"#define\s+VOICE_SOFT_LIMIT_CEIL\s+(\d+)", self.audio_h)
        self.assertIsNotNone(m_ceil)
        ceil_val = int(m_ceil.group(1))
        self.assertLessEqual(ceil_val, 9500, "Voice ceiling must stay <= 9500 to prevent MAX98357A UVLO sag!")

        # Must NOT multiply 9,175-peak wifi_err_voice_pcm or boot_voice_pcm by * 3 anymore
        self.assertNotIn("wifi_err_voice_pcm[i + j] * 3", self.audio_h)
        self.assertNotIn("boot_voice_pcm[i + j] * 3", self.audio_h)

        # Must include extra silent lead-in before wifi error prompt (raw file starts at 32ms)
        self.assertIn("speaker_write_silence_ms(100)", self.audio_h)

        # Verify mathematical properties of SpeakerVoiceDsp on real PROGMEM waveforms
        def sim_dsp(samples, gain_num, gain_den, knee=6200, ceil=ceil_val):
            px = py = 0
            out = []
            for x in samples:
                y = int((236 * (py + x - px)) / 256)
                px, py = x, y
                val = int((y * gain_num) / gain_den)
                if val > knee:
                    val = knee + int((val - knee) / 4)
                    if val > ceil:
                        val = ceil
                elif val < -knee:
                    val = -knee + int((val + knee) / 4)
                    if val < -ceil:
                        val = -ceil
                out.append(val)
            return out

        for rel_path, gn, gd in [
            ("src/boot_voice_data.h", 20, 10),
            ("src/wifi_error_voice_data.h", 11, 10),
        ]:
            txt = read_file(rel_path)
            m_arr = re.search(r"\{(.*?)\}", txt, re.S)
            self.assertIsNotNone(m_arr)
            raw = [int(v) for v in m_arr.group(1).split(",") if v.strip()]
            proc = sim_dsp(raw, gn, gd)
            peak = max(abs(v) for v in proc)
            self.assertLessEqual(peak, ceil_val, f"{rel_path} peak {peak} exceeded safe UVLO ceiling {ceil_val}")
            # Verify 100ms sliding RMS stays well below play_startup_chime() (~4596 RMS)
            max_rms = 0.0
            for i in range(0, len(proc), 1600):
                seg = proc[i : i + 1600]
                if seg:
                    rms = (sum(v * v for v in seg) / len(seg)) ** 0.5
                    if rms > max_rms:
                        max_rms = rms
            self.assertLess(max_rms, 4200.0, f"{rel_path} max 100ms RMS {max_rms:.0f} too high for breadboard rail!")
            self.assertGreater(max_rms, 1800.0, f"{rel_path} max 100ms RMS {max_rms:.0f} too quiet!")


class TestWifiDisconnectAlertBehavior(unittest.TestCase):
    def test_drop_after_connected_debounces_5s_and_plays_once_until_recovery(self):
        sim = WifiDisconnectAlertSim(connected_at_boot=True)
        sim.update(1000, wifi_down=False)
        self.assertEqual(sim.alert_bursts, 0)

        # Wi-Fi drops at t=2000ms
        sim.update(2000, wifi_down=True)
        sim.update(5500, wifi_down=True)  # 3.5s -> no false trigger yet
        self.assertEqual(sim.alert_bursts, 0)

        # At t=7100ms (5.1s down) -> plays "Lỗi kết nối Wi-Fi" x2 ONCE
        sim.update(7100, wifi_down=True)
        self.assertEqual(sim.alert_bursts, 1)

        # Stays down for 60s -> NEVER repeats/spams
        sim.update(30000, wifi_down=True)
        sim.update(67000, wifi_down=True)
        self.assertEqual(sim.alert_bursts, 1)

        # Wi-Fi recovers -> resets flag & plays gentle chime
        sim.update(70000, wifi_down=False)
        self.assertEqual(sim.reconnect_chimes, 1)
        self.assertFalse(sim.wifi_err_announced)

        # Second outage -> triggers cleanly again after 5s
        sim.update(80000, wifi_down=True)
        sim.update(85200, wifi_down=True)
        self.assertEqual(sim.alert_bursts, 2)

    def test_boot_without_wifi_debounces_10s_and_qr_screen_suppresses(self):
        sim = WifiDisconnectAlertSim(connected_at_boot=False)
        sim.update(5000, wifi_down=True)
        self.assertEqual(sim.alert_bursts, 0, "Must wait 10s on cold boot before announcing Wi-Fi error")

        # User opens QR screen to configure Wi-Fi -> suppressed cleanly
        sim.update(12000, wifi_down=True, suppress_alert=True)
        self.assertEqual(sim.alert_bursts, 0)

        # User closes QR without Wi-Fi -> waits full 10s then announces once
        sim.update(13000, wifi_down=True, suppress_alert=False)
        sim.update(22000, wifi_down=True, suppress_alert=False)
        self.assertEqual(sim.alert_bursts, 0)
        sim.update(23500, wifi_down=True, suppress_alert=False)
        self.assertEqual(sim.alert_bursts, 1)


class TestSingleHardwareMicEmbeddedDashboard(unittest.TestCase):
    def setUp(self):
        self.web_h = read_file("src/embedded_web_server.h")

    def test_no_browser_or_phone_microphone_apis_in_embedded_ui(self):
        self.assertNotIn("getUserMedia", self.web_h, "Browser/phone microphone MUST be removed (INMP441 only)!")
        self.assertNotIn("SpeechRecognition", self.web_h, "Browser Web Speech API MUST be removed (INMP441 only)!")
        self.assertNotIn("webkitSpeechRecognition", self.web_h)

    def test_assistant_reply_card_and_routes_present(self):
        for el_id in ("reply-status-pill", "reply-user-cmd", "reply-answer-text", "reply-history-list"):
            self.assertIn(f'id="{el_id}"', self.web_h)
        self.assertIn('"/api/mic"', self.web_h)
        self.assertIn('"/api/voice_event"', self.web_h)
        self.assertIn('"/api/speaker/wifi_error"', self.web_h)


class TestPcServerInmp441Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = load_server_app()
        cls.app_src = read_file("server/app.py")

    def test_pc_server_uses_exclusively_udp_12345_no_laptop_mic(self):
        self.assertEqual(self.app.UDP_AUDIO_PORT, 12345)
        self.assertNotIn("sounddevice", self.app_src)
        self.assertNotIn("pyaudio", self.app_src)
        self.assertIn("udp_audio_receiver", self.app_src)

    def test_silent_pcm_produces_flat_zero_visualizer(self):
        # Quiet room noise (< 180 peak) must yield 100% flat zero waveform & zero spectrogram
        quiet_pcm = struct.pack("<256h", *([25, -20] * 128))
        peak, rms, wave_pts, spec_bins = self.app.compute_pcm_metrics(quiet_pcm)
        self.assertLess(peak, 180)
        self.assertTrue(all(v == 0.0 for v in wave_pts), "Idle waveform must be completely flat (0.0)!")
        self.assertTrue(all(v == 0.0 for v in spec_bins), "Idle spectrogram must be completely silent (0.0)!")

    def test_wake_word_and_vietnamese_command_engine(self):
        has_wake, ww, rem = self.app.check_wake_word("Hey Shine, bật chế độ học bài")
        self.assertTrue(has_wake)
        self.assertEqual(ww, "hey shine")
        self.assertEqual(rem, "bật chế độ học bài")

        tel = {
            "brightness": 50,
            "cct": 4000,
            "mode": 0,
            "temperature": 28.5,
            "humidity": 60.0,
            "distance_cm": 42.0,
            "session_sec": 900,
            "battery_soc": 85,
            "is_dc": True,
            "is_charging": False,
        }

        res_study = self.app.interpret_vietnamese_command(rem, tel)
        self.assertEqual(res_study["lamp_cmd"], (1, 80, 5000, 0))
        self.assertIn("Học Tập", res_study["reply"])

        res_temp = self.app.interpret_vietnamese_command("nhiệt độ phòng bao nhiêu", tel)
        self.assertIsNone(res_temp["lamp_cmd"])
        self.assertIn("28.5", res_temp["reply"])

        res_pct = self.app.interpret_vietnamese_command("chỉnh độ sáng 65%", tel)
        self.assertEqual(res_pct["lamp_cmd"], (1, 65, 4000, 5))

    def test_vietnamese_homophones_nbest_negation_and_context(self):
        tel = {
            "lamp_power": 1,
            "brightness": 80,
            "cct": 5000,
            "mode": 0,
            "temperature": 29.0,
            "humidity": 58.0,
            "lux": 18.0,
            "distance_cm": 40.0,
            "session_sec": 1800,
            "battery_soc": 90,
            "is_dc": True,
            "is_charging": False,
        }

        # 1. Homophone wake words & commands
        has_w, ww, rem = self.app.check_wake_word("đè nơi bậc đèn lên tám mươi phần trăm")
        self.assertTrue(has_w)
        self.assertEqual(ww, "đèn ơi")
        self.assertIn("bật đèn", rem)
        self.assertIn("80 phần trăm", rem)

        has_w2, _, rem2 = self.app.check_wake_word("hây sai tắc đèn đi")
        self.assertTrue(has_w2)
        res_off = self.app.interpret_vietnamese_command(rem2, tel, allow_llm=False)
        self.assertEqual(res_off["lamp_cmd"][0], 0)

        # 2. N-Best candidate ranking picks smart-lamp domain transcript over higher-ranked generic phrase
        nbest = {
            "alternative": [
                {"transcript": "tắc đường đi", "confidence": 0.85},
                {"transcript": "tắt đèn đi", "confidence": 0.72},
            ]
        }
        self.assertEqual(self.app.select_best_vietnamese_transcript(nbest), "tắt đèn đi")

        # 3. Negation guard prevents "đừng tắt đèn" from turning lamp OFF
        res_neg = self.app.interpret_vietnamese_command("đừng tắt đèn nhé", tel, allow_llm=False)
        self.assertIsNone(res_neg["lamp_cmd"])
        self.assertEqual(res_neg["intent_tag"], "negation")

        # 4. Situational eye-comfort context ("chói mắt quá", "tối quá", "mỏi mắt")
        res_glare = self.app.interpret_vietnamese_command("chối mắt quá", tel, allow_llm=False)
        self.assertIsNotNone(res_glare["lamp_cmd"])
        self.assertLess(res_glare["lamp_cmd"][1], 80)
        self.assertLessEqual(res_glare["lamp_cmd"][2], 3500)

        res_dark = self.app.interpret_vietnamese_command("tôi quá không thấy chữ", tel, allow_llm=False)
        self.assertEqual(res_dark["lamp_cmd"][0], 1)
        self.assertGreaterEqual(res_dark["lamp_cmd"][1], 75)

        # 5. Multi-intent compound command ("bật đèn 60% màu dàng ấm")
        res_comp = self.app.interpret_vietnamese_command("bậc đèn 60% màu dàng ấm", tel, allow_llm=False)
        self.assertEqual(res_comp["lamp_cmd"], (1, 60, 2700, 5))

        # 6. Undo previous state & follow-up continuation context
        res_undo = self.app.interpret_vietnamese_command(
            "quay lại chế độ cũ", tel, context={"prev_lamp_cmd": (1, 40, 4000, 2)}, allow_llm=False
        )
        self.assertEqual(res_undo["lamp_cmd"], (1, 40, 4000, 2))

        res_more = self.app.interpret_vietnamese_command(
            "thêm chút nữa", tel, context={"last_intent": "dimmer"}, allow_llm=False
        )
        self.assertEqual(res_more["lamp_cmd"][1], 65)

        # 7. AI JSON validator safely clamps & rejects malformed commands
        self.assertEqual(self.app._validate_ai_lamp_cmd([1, 150, 2000, 9]), (1, 100, 2700, 5))
        self.assertEqual(self.app._validate_ai_lamp_cmd([0, 80, 4000, 1]), (0, 0, 4000, 1))
        self.assertIsNone(self.app._validate_ai_lamp_cmd("bad"))

    def test_context_repair_situational_life_and_nonsense_filter(self):
        tel_on = {
            "lamp_power": 1,
            "brightness": 80,
            "cct": 5000,
            "mode": 0,
            "lux": 35.0,
            "session_sec": 2400,
        }
        tel_off = {
            "lamp_power": 0,
            "brightness": 0,
            "cct": 4000,
            "mode": 0,
            "lux": 20.0,
            "session_sec": 0,
        }

        # 1. State-aware ASR repair ("cắt đèn" while ON -> OFF; "bắt đèn" while OFF -> ON)
        res_off = self.app.interpret_vietnamese_command("cắt đèn", tel_on, allow_llm=False)
        self.assertEqual(res_off["lamp_cmd"][0], 0)
        self.assertFalse(res_off.get("ignore", False))

        res_on = self.app.interpret_vietnamese_command("bắt đèn", tel_off, allow_llm=False)
        self.assertEqual(res_on["lamp_cmd"][0], 1)

        # 2. Situational life context ("chuẩn bị ngủ", "không thấy chữ", "mỏi lưng quá")
        res_sleep = self.app.interpret_vietnamese_command("anh chuẩn bị ngủ rồi", tel_on, allow_llm=False)
        self.assertEqual(res_sleep["lamp_cmd"][0], 0)

        res_read = self.app.interpret_vietnamese_command("không thấy chữ đâu hết", tel_on, allow_llm=False)
        self.assertEqual(res_read["lamp_cmd"][0], 1)
        self.assertGreaterEqual(res_read["lamp_cmd"][1], 75)

        res_rest = self.app.interpret_vietnamese_command("ngồi nãy giờ mỏi lưng quá", tel_on, allow_llm=False)
        self.assertEqual(res_rest["lamp_cmd"], (1, 35, 3000, 3))

        # 3. Local nonsense / noise filter silently ignores meaningless short gibberish
        res_noise = self.app.interpret_vietnamese_command("bình gói", tel_on, allow_llm=False)
        self.assertTrue(res_noise.get("ignore", False))
        self.assertIsNone(res_noise["lamp_cmd"])
        self.assertEqual(res_noise["reply"], "")

        # 4. AI JSON structured "ignore" response stays silent
        parsed_ign = self.app._parse_ai_context_response(
            {"intent": "ignore", "lamp_cmd": None, "action": "Lọc nhiễu", "reply": ""},
            "AI Gemini",
            "ai_gemini",
        )
        self.assertTrue(parsed_ign["ignore"])
        self.assertIsNone(parsed_ign["lamp_cmd"])
        self.assertEqual(parsed_ign["reply"], "")

    def test_long_multi_clause_and_self_correction_prefers_final_intent(self):
        tel = {"lamp_power": 1, "brightness": 50, "cct": 4000, "mode": 0, "lux": 30.0, "session_sec": 300}

        # 1. Self-correction ("mở đèn à thôi tắt đèn đi" -> OFF)
        res_corr = self.app.interpret_vietnamese_command("mở đèn à thôi tắt đèn đi", tel, allow_llm=False)
        self.assertEqual(res_corr["lamp_cmd"][0], 0)
        self.assertIn("Chốt ý cuối", res_corr["action"])

        # 2. Long conflicting sentence WITH commas -> resolves to final clause ("phòng tôi hơi tối")
        long_commas = (
            "mở đèn, tắt đèn, chuyển sang chế độ học tập, chuyển sang chế độ đọc sách, "
            "tôi sắp đi ngủ, tăng sáng thêm 5%, giảm độ sáng, tôi thấy chói mắt, "
            "tăng độ sáng lên 70%, tắt đèn, mở đèn, phòng tôi hơi tối"
        )
        res_long = self.app.interpret_vietnamese_command(long_commas, tel, allow_llm=False)
        self.assertEqual(res_long["lamp_cmd"][0], 1)
        self.assertGreaterEqual(res_long["lamp_cmd"][1], 75)

        # 3. Same long conflicting sentence WITHOUT commas (Google STT run-on output)
        long_runon = long_commas.replace(",", "")
        res_runon = self.app.interpret_vietnamese_command(long_runon, tel, allow_llm=False)
        self.assertEqual(res_runon["lamp_cmd"][0], 1)
        self.assertGreaterEqual(res_runon["lamp_cmd"][1], 75)

    def test_relative_percent_coalescing_local_negation_and_word_boundaries(self):
        tel = {"lamp_power": 1, "brightness": 80, "cct": 4000, "mode": 5, "lux": 40.0, "session_sec": 600}

        # 1. Relative increase/decrease % must NOT overwrite absolute brightness!
        res_up = self.app.interpret_vietnamese_command("tăng sáng thêm 15%", tel, allow_llm=False)
        self.assertEqual(res_up["lamp_cmd"], (1, 95, 4000, 5))

        res_down = self.app.interpret_vietnamese_command("giảm sáng bớt 25%", tel, allow_llm=False)
        self.assertEqual(res_down["lamp_cmd"], (1, 55, 4000, 5))

        # Explicit absolute target still sets exact brightness
        res_abs = self.app.interpret_vietnamese_command("tăng độ sáng lên 90%", tel, allow_llm=False)
        self.assertEqual(res_abs["lamp_cmd"], (1, 90, 4000, 5))

        # Explicit Kelvin support
        res_kelvin = self.app.interpret_vietnamese_command("chỉnh nhiệt màu 4500K", tel, allow_llm=False)
        self.assertEqual(res_kelvin["lamp_cmd"][2], 4500)

        # 2. Local negation in 1 clause must NOT block valid 2nd clause!
        tel50 = dict(tel, brightness=50)
        res_neg_plus = self.app.interpret_vietnamese_command("đừng tắt đèn, tăng sáng thêm 20%", tel50, allow_llm=False)
        self.assertEqual(res_neg_plus["lamp_cmd"], (1, 70, 4000, 5))

        # 3. Sequential multi-clause State Coalescing keeps all valid clauses
        tel_off = dict(tel, lamp_power=0, brightness=0)
        res_seq = self.app.interpret_vietnamese_command("bật đèn, sau đó chuyển sang chế độ học bài", tel_off, allow_llm=False)
        self.assertEqual(res_seq["lamp_cmd"], (1, 80, 5000, 0))

        # 4. Word-boundary guard prevents false positives ("nổi bật", "viết tắt")
        res_fp1 = self.app.interpret_vietnamese_command("câu này rất nổi bật", tel, allow_llm=False)
        self.assertIsNone(res_fp1["lamp_cmd"])
        res_fp2 = self.app.interpret_vietnamese_command("từ này viết tắt sao", tel, allow_llm=False)
        self.assertIsNone(res_fp2["lamp_cmd"])

        # 5. Advisory question routes to advisory/AI instead of blindly firing preset
        res_adv = self.app.interpret_vietnamese_command("đọc sách buổi tối nên để đèn mấy phần trăm", tel, allow_llm=False)
        self.assertIsNone(res_adv["lamp_cmd"])
        self.assertTrue(res_adv.get("expect_followup"))
        self.assertEqual(res_adv.get("suggested_cmd"), (1, 70, 4000, 1))

    def test_tts_normalizer_chunking_and_pure_python_scaling(self):
        # 1. Speech normalizer converts 5000K, °C, %, USB-C, markdown cleanly
        norm = self.app.normalize_text_for_tts("**Đã bật** mức 80% ánh sáng 5000K, 28°C, nguồn USB-C.")
        self.assertIn("80 phần trăm", norm)
        self.assertIn("5000 kelvin", norm)
        self.assertIn("độ C", norm)
        self.assertIn("U S B C", norm)
        self.assertNotIn("**", norm)

        # 2. Google TTS chunker never splits mid-word
        long_txt = "Đây là một câu tiếng Việt rất dài " * 12
        chunks = self.app._split_tts_chunks(long_txt, max_len=120)
        self.assertGreaterEqual(len(chunks), 3)
        for ch in chunks:
            self.assertLessEqual(len(ch), 120)
        self.assertEqual(" ".join(chunks), re.sub(r"\s+", " ", long_txt.strip()))

        # 3. Pure-Python fallback safely scales full-scale PCM down to ~0.28 ceiling
        full_scale = struct.pack("<800h", *([30000, -30000] * 400))
        scaled = self.app._scale_and_fade_pcm_pure_python(full_scale, target_ratio=0.28)
        out_samples = struct.unpack(f"<{len(scaled)//2}h", scaled)
        self.assertLessEqual(max(abs(s) for s in out_samples), 9500)
        self.assertGreater(max(abs(s) for s in out_samples), 7000)

    def test_two_way_pending_question_dnd_and_proactive_companion(self):
        tel = {
            "lamp_power": 0,
            "brightness": 0,
            "cct": 4000,
            "mode": 0,
            "lux": 20.0,
            "distance_cm": 40.0,
            "temperature": 27.0,
            "humidity": 55.0,
            "presence": True,
            "session_sec": 0,
            "overdue": False,
        }

        # 1. Confirming a pending proactive question executes suggested_cmd
        pending = {"question": "Bật chế độ Học Tập không?", "suggested_cmd": (1, 80, 5000, 0)}
        res_yes = self.app.interpret_vietnamese_command("ừ bật đi", tel, context={"pending_question": pending}, allow_llm=False)
        self.assertEqual(res_yes["lamp_cmd"], (1, 80, 5000, 0))
        self.assertTrue(res_yes.get("clear_pending"))

        res_no = self.app.interpret_vietnamese_command("thôi không cần", tel, context={"pending_question": pending}, allow_llm=False)
        self.assertIsNone(res_no["lamp_cmd"])
        self.assertTrue(res_no.get("clear_pending"))

        # 2. Focus DND mode command sets dnd_minutes=45
        res_dnd = self.app.interpret_vietnamese_command("tập trung học đừng làm phiền", tel, allow_llm=False)
        self.assertEqual(res_dnd.get("dnd_minutes"), 45)

        # 3. ProactiveCompanionEngine: arrival after >=60s absence in dark room offers Study Mode
        eng = self.app.ProactiveCompanionEngine()
        tel_absent = dict(tel, presence=False)
        self.assertIsNone(eng.evaluate(tel_absent, now=1000.0, is_connected=True, dnd_until=0.0, busy=False))
        ev_arrive = eng.evaluate(tel, now=1070.0, is_connected=True, dnd_until=0.0, busy=False)
        self.assertIsNotNone(ev_arrive)
        self.assertEqual(ev_arrive["suggested_cmd"], (1, 80, 5000, 0))
        self.assertTrue(ev_arrive["open_followup"])

        # DND suppresses proactive nudges cleanly
        tel_hunch = dict(tel, distance_cm=15.0)
        self.assertIsNone(eng.evaluate(tel_hunch, now=1100.0, is_connected=True, dnd_until=2000.0, busy=False))

        # Sustained hunching >=12s triggers spoken nudge (with 4-min cooldown)
        self.assertIsNone(eng.evaluate(tel_hunch, now=2100.0, is_connected=True, dnd_until=0.0, busy=False))
        ev_hunch = eng.evaluate(tel_hunch, now=2115.0, is_connected=True, dnd_until=0.0, busy=False)
        self.assertIsNotNone(ev_hunch)
        self.assertIn("cúi", ev_hunch["reply"])
        # Cooldown prevents spam 30s later
        self.assertIsNone(eng.evaluate(tel_hunch, now=2145.0, is_connected=True, dnd_until=0.0, busy=False))

        # Overdue 45m triggers interactive rest question with Relax Mode suggestion
        tel_over = dict(tel, distance_cm=40.0, session_sec=2760, overdue=True)
        ev_over = eng.evaluate(tel_over, now=3000.0, is_connected=True, dnd_until=0.0, busy=False)
        self.assertIsNotNone(ev_over)
        self.assertEqual(ev_over["suggested_cmd"], (1, 35, 3000, 3))
        self.assertTrue(ev_over["open_followup"])

    def test_cross_module_conflict_fixes_level_b(self):
        # Fix #6: classify_posture aligns with OLED/Voice 25-65cm standard
        self.assertIn("chuẩn", self.app.classify_posture(55.0).lower())
        self.assertIn("65-100", self.app.classify_posture(80.0))
        self.assertIn("rời bàn", self.app.classify_posture(110.0).lower())

        # Fix #2: PC Server sends lamp commands exclusively on UDP 12347 (no duplicate 12346 send)
        m_send = re.search(r"def send_lamp_command\(.*?\n(?=    def )", self.app_src, re.S)
        self.assertIsNotNone(m_send)
        self.assertIn("UDP_SPEAKER_PORT", m_send.group(0))
        self.assertNotIn("UDP_DISCOVERY_PORT", m_send.group(0))

        # Fix #4: Sequential speaker queue & ID-tagged TCP pull
        self.assertIn("g_speaker_queue", self.app_src)
        self.assertIn("def speaker_dispatch_worker(", self.app_src)
        self.assertIn("[VOICE_PULL:{AUDIO_SAMPLE_RATE}:{total_bytes}:{tts_id}]", self.app_src)

        audio_h = read_file("src/audio/audio_subsystem.h")
        self.assertIn("GET /api/tts_pcm?id=%u", audio_h)
        self.assertIn("lighting.update();", audio_h)

        # Fix #1 & #3: LAMP_STATE sync, [SET_DND:] handler & online/offline reflex separation
        main_cpp = read_file("src/main.cpp")
        self.assertIn('\\"type\\":\\"LAMP_STATE\\"', main_cpp)
        self.assertIn("[SET_DND:", main_cpp)
        self.assertIn("load_mic_mute_from_nvs()", main_cpp)
        self.assertIn("g_udp_backoff_until_ms", main_cpp)
        self.assertIn("s_last_udp_sensor_ms", main_cpp)
        self.assertIn("g_udp_backoff_until_ms", audio_h)

        reflex_h = read_file("src/core/offline_reflex.h")
        self.assertIn("void setDndMode(", reflex_h)
        self.assertIn("!m_dnd_active && m_is_offline", reflex_h)

        # Fix #2 (ESP32 side): NVS change-guard in lighting_manager.h
        lighting_h = read_file("src/lighting_manager.h")
        self.assertIn("m_nvs_saved_mode", lighting_h)
        self.assertIn("m_nvs_saved_cct", lighting_h)
        self.assertIn("m_nvs_saved_br", lighting_h)

        # Fix #5 + mic_muted NVS persistence in embedded_web_server.h
        web_h = read_file("src/embedded_web_server.h")
        self.assertIn("load_mic_mute_from_nvs", web_h)
        self.assertIn("save_mic_mute_to_nvs", web_h)
        self.assertIn("lighting.getCct()", web_h)
        self.assertNotIn("int pwr = -1;", web_h)

        # Fix #7: Power discharge counter threshold matches real full-board idle draw
        power_h = read_file("src/power_manager.h")
        self.assertIn("current_mag >= 240.0f", power_h)

        # ENOMEM / SoftAP congestion guards in mic_stream_task
        self.assertIn("noise_mae_ema", audio_h)
        self.assertIn("udp_backoff_until_ms", audio_h)
        self.assertIn("softap_busy", audio_h)
        self.assertIn("softAPgetStationNum()", audio_h)


if __name__ == "__main__":
    unittest.main()
