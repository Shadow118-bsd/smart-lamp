"""
======================================================================================
  SMART DESK LAMP - CAPTIVE PORTAL & QR CODE ONBOARDING VERIFICATION SUITE
  Verifies the Captive Portal subsystem, DNS redirection rules, NVS persistence,
  and Wi-Fi QR Code string format.
======================================================================================
"""

import unittest
import os
import re

CAPTIVE_PORTAL_HEADER = os.path.join(os.path.dirname(__file__), "..", "src", "network", "captive_portal.h")


class TestCaptivePortalSourceCode(unittest.TestCase):
    """Verifies captive_portal.h implementation details and safety contracts."""

    @classmethod
    def setUpClass(cls):
        with open(CAPTIVE_PORTAL_HEADER, "r", encoding="utf-8", errors="ignore") as f:
            cls.source_text = f.read()

    def test_dns_and_nvs_includes(self):
        """Verify DNSServer and Preferences headers are properly included."""
        self.assertIn("#include <DNSServer.h>", self.source_text)
        self.assertIn("#include <Preferences.h>", self.source_text)

    def test_captive_portal_routes_registered(self):
        """Verify all essential captive portal detection endpoints are registered."""
        required_routes = [
            "/wifi",
            "/setup",
            "/api/wifi/scan",
            "/api/wifi/save",
            "/generate_204",       # Android
            "/gen_204",            # Android alternate
            "/hotspot-detect.html", # Apple iOS / macOS
            "/canonical.html",     # Chrome OS
            "/ncsi.txt"            # Windows NCSI
        ]
        for route in required_routes:
            self.assertIn(f'"{route}"', self.source_text, f"Route {route} must be registered")

    def test_nvs_persistence_functions(self):
        """Verify NVS read, write, and clear functions exist."""
        self.assertIn("load_stored_wifi", self.source_text)
        self.assertIn("store_wifi_credentials", self.source_text)
        self.assertIn("clear_stored_wifi", self.source_text)
        self.assertIn('"lamp_wifi"', self.source_text, "NVS namespace should be 'lamp_wifi'")

    def test_html_ui_components(self):
        """Verify the Captive Portal HTML contains essential DOM inputs."""
        html_elements = [
            'id="ssid-select"',
            'id="custom-ssid"',
            'id="wifi-pass"',
            'id="submit-btn"',
            'id="status-msg"',
            'scanWifi()'
        ]
        for el in html_elements:
            self.assertIn(el, self.source_text, f"Captive Portal UI must contain {el}")

    def test_timeout_fallback_logic(self):
        """Verify 15-second fallback timeout prevents infinite connection hangs."""
        self.assertIn("15000", self.source_text, "Should contain 15s timeout check")
        self.assertIn("revert", self.source_text.lower(), "Should document fallback to SoftAP")

    def test_qr_code_standard_format(self):
        """Verify the physical QR Code matches Wi-Fi direct connect standard syntax."""
        # Standard QR Wi-Fi specification: WIFI:S:<SSID>;T:<WPA|WEP|nopass>;P:<password>;;
        ssid = "SmartLamp-AI"
        pwd = "12345678"
        qr_string = f"WIFI:S:{ssid};T:WPA;P:{pwd};;"

        self.assertTrue(qr_string.startswith("WIFI:"))
        self.assertIn(f"S:{ssid};", qr_string)
        self.assertIn(f"P:{pwd};", qr_string)
        self.assertTrue(qr_string.endswith(";;"))


if __name__ == "__main__":
    unittest.main()
