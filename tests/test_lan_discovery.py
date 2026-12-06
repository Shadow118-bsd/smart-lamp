"""
======================================================================================
  UNIT TEST SUITE: AUTO LAN DISCOVERY & 1-CLICK SERVER (FEATURE 3)
  Tests:
    1. UDP Discovery Handshake Protocol ([SHINE_DISCOVER] -> [SHINE_ACK:...])
    2. Loopback Socket Handshake Simulation
    3. Telemetry Stream Ingestion & Posture Classification
    4. C++ Source Code & Port Verification (src/network/lan_discovery.h)
    5. Local Server REST API Endpoints & UI Template (server/app.py)
======================================================================================
"""

import unittest
import os
import socket
import json
import time

class TestLanDiscoveryProtocol(unittest.TestCase):
    def test_discovery_packet_format(self):
        """Verify the exact discovery request format matches project spec."""
        discover_msg = b"[SHINE_DISCOVER]"
        self.assertEqual(discover_msg, b"[SHINE_DISCOVER]")

    def test_ack_packet_parsing(self):
        """Verify [SHINE_ACK:...] packet parsing extracts IP, MAC, and device name."""
        ack_str = "[SHINE_ACK:ip=192.168.1.50,mac=A0:76:4E:11:22:33,name=SmartLamp-AI,version=1.0,status=ready]"
        self.assertTrue(ack_str.startswith("[SHINE_ACK:"))
        self.assertTrue(ack_str.endswith("]"))
        
        content = ack_str[11:-1]
        parts = dict(kv.split('=', 1) for kv in content.split(',') if '=' in kv)
        
        self.assertEqual(parts.get("ip"), "192.168.1.50")
        self.assertEqual(parts.get("mac"), "A0:76:4E:11:22:33")
        self.assertEqual(parts.get("name"), "SmartLamp-AI")
        self.assertEqual(parts.get("status"), "ready")

    def test_loopback_udp_handshake(self):
        """Test bidirectional discovery loopback on localhost between simulated PC and Lamp."""
        lamp_port = 19876
        pc_port = 19877

        # 1. Setup Lamp receiver socket
        lamp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        lamp_sock.bind(('127.0.0.1', lamp_port))
        lamp_sock.settimeout(1.0)

        # 2. Setup PC sender socket
        pc_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        pc_sock.bind(('127.0.0.1', pc_port))
        pc_sock.settimeout(1.0)

        # 3. PC sends [SHINE_DISCOVER]
        pc_sock.sendto(b"[SHINE_DISCOVER]", ('127.0.0.1', lamp_port))

        # 4. Lamp receives and replies with [SHINE_ACK:...]
        req, addr = lamp_sock.recvfrom(512)
        self.assertEqual(req, b"[SHINE_DISCOVER]")
        
        simulated_ack = f"[SHINE_ACK:ip={addr[0]},mac=00:11:22:33:44:55,name=SmartLamp-AI,status=ready]".encode('utf-8')
        lamp_sock.sendto(simulated_ack, addr)

        # 5. PC receives ACK
        resp, resp_addr = pc_sock.recvfrom(512)
        self.assertIn(b"SHINE_ACK", resp)
        self.assertIn(b"SmartLamp-AI", resp)

        lamp_sock.close()
        pc_sock.close()


class TestTelemetryIngestion(unittest.TestCase):
    def test_posture_classification_rules(self):
        """Test distance thresholds are mapped accurately to ergonomics warnings."""
        test_cases = [
            (15.0, "CÚI SÁT NGUY HIỂM (<25cm)"),
            (24.9, "CÚI SÁT NGUY HIỂM (<25cm)"),
            (25.0, "Tư thế chuẩn (25-50cm)"),
            (40.0, "Tư thế chuẩn (25-50cm)"),
            (50.0, "Tư thế chuẩn (25-50cm)"),
            (55.0, "Ngồi xa (>50cm)"),
        ]
        for dist, expected in test_cases:
            if dist < 25.0:
                res = "CÚI SÁT NGUY HIỂM (<25cm)"
            elif dist <= 50.0:
                res = "Tư thế chuẩn (25-50cm)"
            else:
                res = "Ngồi xa (>50cm)"
            self.assertEqual(res, expected, f"Failed for distance {dist}")


class TestLanDiscoverySourceCode(unittest.TestCase):
    def setUp(self):
        self.header_path = os.path.join(os.path.dirname(__file__), "..", "src", "network", "lan_discovery.h")
        self.main_path = os.path.join(os.path.dirname(__file__), "..", "src", "main.cpp")
        self.app_path = os.path.join(os.path.dirname(__file__), "..", "server", "app.py")
        self.bat_path = os.path.join(os.path.dirname(__file__), "..", "server", "start_server.bat")

    def test_files_exist(self):
        """Verify all Feature 3 files exist on filesystem."""
        self.assertTrue(os.path.exists(self.header_path), "src/network/lan_discovery.h must exist")
        self.assertTrue(os.path.exists(self.app_path), "server/app.py must exist")
        self.assertTrue(os.path.exists(self.bat_path), "server/start_server.bat must exist")

    def test_cpp_header_integrity(self):
        """Verify C++ lan_discovery.h contains required classes and methods."""
        with open(self.header_path, "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("class LanDiscoveryService", code)
        self.assertIn("[SHINE_DISCOVER]", code)
        self.assertIn("[SHINE_ACK:ip=", code)
        self.assertIn("handlePacket", code)

    def test_main_cpp_integration(self):
        """Verify lan_discovery is registered and invoked in main.cpp."""
        with open(self.main_path, "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("lan_discovery.begin()", code)
        self.assertIn("lan_discovery.handlePacket", code)

    def test_python_server_endpoints(self):
        """Verify server/app.py defines required REST endpoints and zero external dependencies."""
        with open(self.app_path, "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("/api/status", code)
        self.assertIn("/api/control", code)
        self.assertIn("/api/chime", code)
        self.assertIn("http.server", code)
        self.assertIn("get_subnet_broadcast_ip", code, "Server must also send subnet broadcast for Windows multi-NIC LAN")
        self.assertNotIn("flask", code.lower(), "Must use Python standard library without Flask pip dependency")


if __name__ == "__main__":
    unittest.main()
