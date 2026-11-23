"""
======================================================================================
  SMART DESK LAMP - WEB SERVER & API VERIFICATION SUITE
  Verifies the embedded web server, REST API endpoints, CORS, JSON schema,
  and lighting control integration.
======================================================================================
"""

import unittest
import urllib.request
import urllib.error
import json
import os
import re

ESP32_IP = "192.168.1.4"
BASE_URL = f"http://{ESP32_IP}"


def is_esp32_web_reachable():
    try:
        req = urllib.request.Request(f"{BASE_URL}/api/data", headers={"User-Agent": "LampTester/1.0"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False


class TestEmbeddedWebServerSourceCode(unittest.TestCase):
    """Verifies that embedded_web_server.h contains correct HTML, routes, and logic contracts."""

    @classmethod
    def setUpClass(cls):
        src_path = os.path.join(os.path.dirname(__file__), "..", "src", "embedded_web_server.h")
        with open(src_path, "r", encoding="utf-8", errors="ignore") as f:
            cls.source_text = f.read()

    def test_routes_registered(self):
        """Verify all essential HTTP routes are defined in init_embedded_web_server."""
        self.assertIn('s_server.on("/", HTTP_GET, handle_root)', self.source_text)
        self.assertIn('s_server.on("/api/data", HTTP_GET, handle_api_data)', self.source_text)
        self.assertIn('s_server.on("/api/lamp", HTTP_GET, handle_api_lamp)', self.source_text)
        self.assertIn('s_server.on("/api/speaker/chime", HTTP_GET, handle_api_speaker_chime)', self.source_text)
        self.assertIn('s_server.on("/api/speaker/voice", HTTP_GET, handle_api_speaker_voice)', self.source_text)

    def test_cors_headers_present(self):
        """Verify Access-Control-Allow-Origin: * is present for cross-origin web/phone access."""
        cors_matches = re.findall(r'Access-Control-Allow-Origin', self.source_text)
        self.assertGreaterEqual(len(cors_matches), 3, "CORS headers should be present on API handlers")

    def test_html_ui_elements(self):
        """Verify critical UI IDs are embedded in INDEX_HTML for DOM manipulation."""
        required_ids = [
            'pwr-btn', 'pwr-text', 'slider-br', 'slider-cct', 'mode-badge',
            'dist-val', 'env-val', 'hum-val', 'lux-val', 'press-val',
            'study-val', 'study-progress', 'posture-banner', 'mic-btn',
            'waveform', 'spectrogram', 'script-list'
        ]
        for el_id in required_ids:
            self.assertIn(f'id="{el_id}"', self.source_text, f"Missing UI element #{el_id} in HTML")

    def test_wake_words_configuration(self):
        """Verify voice assistant wake words include standard greetings."""
        expected_wake_words = ["hey shine", "shine ơi", "đèn ơi"]
        for ww in expected_wake_words:
            self.assertIn(ww, self.source_text, f"Wake word '{ww}' should be configured")


class TestLiveEmbeddedWebServer(unittest.TestCase):
    """Executes live HTTP API requests against physical ESP32 if online on local network."""

    def setUp(self):
        if not is_esp32_web_reachable():
            self.skipTest(f"ESP32 Web Server not reachable at {BASE_URL} (Check Wi-Fi connection)")

    def test_root_html_page(self):
        """Verify GET / returns HTTP 200 and valid HTML page."""
        with urllib.request.urlopen(f"{BASE_URL}/", timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/html", resp.headers.get("Content-Type", ""))
            content = resp.read().decode("utf-8")
            self.assertIn("<title>Đèn Bàn Thông Minh AI</title>", content)
            self.assertIn("SMART LAMP AI", content)

    def test_api_data_schema(self):
        """Verify GET /api/data returns valid JSON with all required telemetry fields."""
        with urllib.request.urlopen(f"{BASE_URL}/api/data", timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "*")
            data = json.loads(resp.read().decode("utf-8"))

            expected_keys = [
                "power", "brightness", "cct", "mode", "dist",
                "temp", "hum", "press", "lux", "motion",
                "presence", "session_sec", "is_overdue", "mic_peak", "mic_online"
            ]
            for key in expected_keys:
                self.assertIn(key, data, f"Missing telemetry key: {key}")

            # Verify reasonable physical bounds
            self.assertIsInstance(data["power"], bool)
            self.assertGreaterEqual(data["brightness"], 0)
            self.assertLessEqual(data["brightness"], 100)
            self.assertGreaterEqual(data["cct"], 2700)
            self.assertLessEqual(data["cct"], 6500)
            self.assertGreaterEqual(data["dist"], 0.0)
            self.assertGreater(data["temp"], -10.0)
            self.assertLess(data["temp"], 70.0)

    def test_api_lamp_control(self):
        """Verify GET /api/lamp can update state and verify reflection in /api/data."""
        # 1. Turn ON at 65% Brightness, 4500K CCT, Mode 1
        url_on = f"{BASE_URL}/api/lamp?pwr=1&br=65&cct=4500&mode=1"
        with urllib.request.urlopen(url_on, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            res_json = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(res_json.get("status"), "OK")

        # 2. Verify state updated in /api/data
        with urllib.request.urlopen(f"{BASE_URL}/api/data", timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(data["power"])
            self.assertEqual(data["brightness"], 65)
            self.assertEqual(data["cct"], 4500)
            self.assertEqual(data["mode"], 1)

        # 3. Turn OFF (0%)
        url_off = f"{BASE_URL}/api/lamp?pwr=0&br=0&cct=4500&mode=1"
        with urllib.request.urlopen(url_off, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)

        with urllib.request.urlopen(f"{BASE_URL}/api/data", timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertFalse(data["power"])
            self.assertEqual(data["brightness"], 0)

    def test_api_speaker_chime(self):
        """Verify GET /api/speaker/chime triggers chime response."""
        url = f"{BASE_URL}/api/speaker/chime"
        with urllib.request.urlopen(url, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            res_json = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(res_json.get("status"), "CHIME_PLAYED")


if __name__ == "__main__":
    unittest.main()
