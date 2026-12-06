"""
======================================================================================
  SMART DESK LAMP — 1-CLICK LOCAL PC SERVER & AUTO LAN DISCOVERY (FEATURE 3)
  Pure Python 3 Implementation (Zero External Dependencies - No Pip Required)
  
  Features:
    1. Automatic LAN Discovery: Broadcasts [SHINE_DISCOVER] to UDP 12346
    2. Dynamic Handshake: Pairs with ESP32 upon [SHINE_ACK]
    3. Telemetry Stream Receiver: Ingests 10 FPS real-time sensor & battery data
    4. HTTP Glassmorphism Dashboard: Hosts Web UI at http://localhost:8080
    5. Automatic Browser Launch: Opens control panel on 1-click startup
======================================================================================
"""

import sys
import os
import socket
import threading
import time
import json
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# Configuration & Constants
HTTP_PORT = 8080
UDP_DISCOVERY_PORT = 12346
UDP_SPEAKER_PORT = 12347
BROADCAST_IP = "255.255.255.255"

# Shared Global State
g_lock = threading.Lock()
g_lamp_state = {
    "is_connected": False,
    "lamp_ip": None,
    "lamp_mac": None,
    "last_seen_ts": 0,
    "telemetry": {
        "distance_cm": 0.0,
        "lux": 0.0,
        "temperature": 0.0,
        "humidity": 0.0,
        "pressure": 0.0,
        "presence": False,
        "overdue": False,
        "posture_status": "Chưa có dữ liệu",
        "battery_soc": 100,
        "battery_volts": 4.1,
        "is_charging": False,
        "is_dc": True,
        "lamp_power": 0,
        "brightness": 0,
        "cct": 4000,
        "mode": 0
    }
}


def get_local_lan_ip():
    """Detects primary local IPv4 address connected to the LAN."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Does not actually transmit packets, just resolves routing interface
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


def get_subnet_broadcast_ip(lan_ip):
    """Derives /24 subnet broadcast (e.g. 192.168.1.255) from primary LAN IPv4 for Windows multi-NIC reliability."""
    try:
        parts = lan_ip.split(".")
        if len(parts) == 4 and lan_ip != "127.0.0.1":
            return f"{parts[0]}.{parts[1]}.{parts[2]}.255"
    except Exception:
        pass
    return None


class LanDiscoveryManager:
    """Manages UDP discovery broadcasts and incoming ACK handshakes."""
    def __init__(self):
        self.running = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        except Exception:
            pass

    def send_discover_broadcast(self):
        msg = b"[SHINE_DISCOVER]"
        targets = [BROADCAST_IP]
        subnet_bcast = get_subnet_broadcast_ip(get_local_lan_ip())
        if subnet_bcast and subnet_bcast not in targets:
            targets.append(subnet_bcast)
        for target_ip in targets:
            try:
                self.sock.sendto(msg, (target_ip, UDP_DISCOVERY_PORT))
            except Exception:
                pass

    def send_lamp_command(self, cmd_str):
        with g_lock:
            target_ip = g_lamp_state.get("lamp_ip")
        if not target_ip:
            return False
        try:
            # Send to both UDP discovery port and UDP speaker port for instant delivery
            self.sock.sendto(cmd_str.encode('utf-8'), (target_ip, UDP_SPEAKER_PORT))
            self.sock.sendto(cmd_str.encode('utf-8'), (target_ip, UDP_DISCOVERY_PORT))
            return True
        except Exception as e:
            print(f"[SERVER] Error sending command to {target_ip}: {e}")
            return False

    def discovery_worker(self):
        """Periodically broadcasts discovery until paired, then maintains periodic sync."""
        while self.running:
            with g_lock:
                connected = g_lamp_state["is_connected"]
                last_seen = g_lamp_state["last_seen_ts"]
            
            # If lamp was disconnected for > 8 seconds, mark as offline
            if connected and (time.time() - last_seen > 8):
                with g_lock:
                    g_lamp_state["is_connected"] = False
                print("[SERVER] Lamp heartbeat timed out (>8s) -> Marked as Offline.")

            # Broadcast discovery: fast (2s) when searching, slower (8s) when connected
            self.send_discover_broadcast()
            interval = 8.0 if connected else 2.5
            time.sleep(interval)


def udp_telemetry_listener(lan_mgr):
    """Listens on UDP 12346 for [SHINE_ACK:...] and real-time telemetry packets."""
    listen_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    except Exception:
        pass
    listen_sock.bind(('0.0.0.0', UDP_DISCOVERY_PORT))
    print(f"[SERVER] UDP Listener bound to port {UDP_DISCOVERY_PORT}")

    while True:
        try:
            data, addr = listen_sock.recvfrom(2048)
            sender_ip = addr[0]
            text = data.decode('utf-8', errors='ignore').strip()

            now = time.time()
            if text.startswith("[SHINE_ACK:"):
                # Handshake ACK from lamp
                # Parse: [SHINE_ACK:ip=...,mac=...,name=SmartLamp-AI,version=1.0,status=ready]
                content = text[11:-1]
                parts = dict(kv.split('=', 1) for kv in content.split(',') if '=' in kv)
                
                with g_lock:
                    g_lamp_state["is_connected"] = True
                    g_lamp_state["lamp_ip"] = parts.get("ip", sender_ip)
                    g_lamp_state["lamp_mac"] = parts.get("mac", "Unknown")
                    g_lamp_state["last_seen_ts"] = now
                print(f"[SERVER] Handshake Success! Paired with Smart Lamp at {sender_ip} (MAC: {parts.get('mac')})")

            elif text.startswith("[JSON:") or text.startswith("{"):
                # Ingest Telemetry JSON from lamp
                json_str = text[6:] if text.startswith("[JSON:") else text
                if json_str.endswith("]"):
                    json_str = json_str[:-1]
                try:
                    telemetry_obj = json.loads(json_str)
                    with g_lock:
                        g_lamp_state["is_connected"] = True
                        g_lamp_state["lamp_ip"] = sender_ip
                        g_lamp_state["last_seen_ts"] = now
                        
                        # Update distance & posture
                        dist = telemetry_obj.get("dist_cm", telemetry_obj.get("dist", 45.0))
                        g_lamp_state["telemetry"]["distance_cm"] = dist
                        if dist < 25.0:
                            g_lamp_state["telemetry"]["posture_status"] = "CÚI SÁT NGUY HIỂM (<25cm)"
                        elif dist <= 50.0:
                            g_lamp_state["telemetry"]["posture_status"] = "Tư thế chuẩn (25-50cm)"
                        else:
                            g_lamp_state["telemetry"]["posture_status"] = "Ngồi xa (>50cm)"

                        g_lamp_state["telemetry"]["lux"] = telemetry_obj.get("lux", 0.0)
                        g_lamp_state["telemetry"]["temperature"] = telemetry_obj.get("temp", 0.0)
                        g_lamp_state["telemetry"]["humidity"] = telemetry_obj.get("hum", 0.0)
                        g_lamp_state["telemetry"]["pressure"] = telemetry_obj.get("press", 0.0)
                        g_lamp_state["telemetry"]["presence"] = bool(telemetry_obj.get("presence", False))
                        g_lamp_state["telemetry"]["overdue"] = bool(telemetry_obj.get("overdue", False))
                        
                        # Ingest lighting info if present
                        if "pwr" in telemetry_obj:
                            g_lamp_state["telemetry"]["lamp_power"] = telemetry_obj["pwr"]
                        if "br" in telemetry_obj:
                            g_lamp_state["telemetry"]["brightness"] = telemetry_obj["br"]
                        if "cct" in telemetry_obj:
                            g_lamp_state["telemetry"]["cct"] = telemetry_obj["cct"]
                        if "mode" in telemetry_obj:
                            g_lamp_state["telemetry"]["mode"] = telemetry_obj["mode"]
                except Exception:
                    pass

            elif text.startswith("[BAT_JSON:") or "soc" in text:
                # Ingest Battery Telemetry
                json_str = text[10:] if text.startswith("[BAT_JSON:") else text
                if json_str.endswith("]"):
                    json_str = json_str[:-1]
                try:
                    bat_obj = json.loads(json_str)
                    with g_lock:
                        g_lamp_state["telemetry"]["battery_soc"] = bat_obj.get("soc", 100)
                        g_lamp_state["telemetry"]["battery_volts"] = bat_obj.get("volts", 4.1)
                        g_lamp_state["telemetry"]["is_charging"] = bool(bat_obj.get("charging", False))
                        g_lamp_state["telemetry"]["is_dc"] = bool(bat_obj.get("dc", True))
                except Exception:
                    pass

        except Exception as e:
            time.sleep(0.1)


# Embedded Single-Page Glassmorphism Dashboard
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Smart Lamp AI — Local Control Hub</title>
    <style>
        :root {
            --primary: #3b82f6;
            --accent: #10b981;
            --danger: #ef4444;
            --warning: #f59e0b;
            --bg: #090d16;
            --card-bg: rgba(22, 30, 49, 0.75);
            --card-border: rgba(255, 255, 255, 0.08);
            --text-main: #f8fafc;
            --text-sub: #94a3b8;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        body { background: radial-gradient(circle at top right, #1e1b4b, #090d16 60%); color: var(--text-main); min-height: 100vh; padding: 24px 16px; }
        .container { max-width: 900px; margin: 0 auto; }
        .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px; flex-wrap: wrap; gap: 12px; }
        .title-group h1 { font-size: 1.6rem; font-weight: 700; display: flex; align-items: center; gap: 10px; }
        .title-group p { font-size: 0.85rem; color: var(--text-sub); margin-top: 4px; }
        .badge { padding: 6px 14px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; display: inline-flex; align-items: center; gap: 6px; }
        .badge-online { background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3); }
        .badge-offline { background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.3); }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; margin-bottom: 20px; }
        .card { background: var(--card-bg); border: 1px solid var(--card-border); border-radius: 16px; padding: 20px; backdrop-filter: blur(12px); box-shadow: 0 8px 32px rgba(0,0,0,0.3); }
        .card-header { font-size: 0.95rem; font-weight: 600; color: var(--text-sub); margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between; }
        .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
        .stat-box { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.05); padding: 12px; border-radius: 12px; }
        .stat-label { font-size: 0.75rem; color: var(--text-sub); }
        .stat-val { font-size: 1.4rem; font-weight: 700; margin-top: 4px; }
        .stat-val span { font-size: 0.8rem; font-weight: normal; color: var(--text-sub); }
        .posture-banner { margin-top: 14px; padding: 12px; border-radius: 12px; font-size: 0.9rem; font-weight: 600; text-align: center; }
        .posture-ok { background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3); }
        .posture-warn { background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); animation: pulse 1.5s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.7; } }
        .control-row { margin-bottom: 18px; }
        .control-row label { display: flex; justify-content: space-between; font-size: 0.85rem; color: var(--text-sub); margin-bottom: 8px; }
        input[type="range"] { width: 100%; height: 8px; border-radius: 4px; background: rgba(255,255,255,0.1); outline: none; -webkit-appearance: none; }
        input[type="range"]::-webkit-slider-thumb { -webkit-appearance: none; width: 20px; height: 20px; border-radius: 50%; background: var(--primary); cursor: pointer; }
        .btn-group { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
        .btn { padding: 10px 16px; border-radius: 10px; border: none; font-size: 0.85rem; font-weight: 600; cursor: pointer; transition: 0.2s; background: rgba(255,255,255,0.08); color: var(--text-main); }
        .btn:hover { background: rgba(255,255,255,0.15); transform: translateY(-1px); }
        .btn-primary { background: var(--primary); }
        .btn-primary:hover { background: #2563eb; }
        .btn-power { background: rgba(239, 68, 68, 0.2); border: 1px solid rgba(239, 68, 68, 0.4); color: #f87171; }
        .btn-power.active { background: rgba(16, 185, 129, 0.25); border-color: #34d399; color: #34d399; }
        .footer { text-align: center; font-size: 0.75rem; color: var(--text-sub); margin-top: 24px; }
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <div class="title-group">
                <h1>💡 Smart Lamp AI <span style="font-size: 0.9rem; font-weight: normal; color: var(--text-sub);">Hub</span></h1>
                <p>Hệ Thống Điều Khiển & Nhận Diện Tự Động Trong Mạng LAN</p>
            </div>
            <div id="statusBadge" class="badge badge-offline">
                <span style="font-size: 1.2rem;">●</span> Đang Tìm Kiếm Đèn...
            </div>
        </header>

        <div class="grid">
            <!-- Card 1: Cảm biến & Tư thế -->
            <div class="card">
                <div class="card-header">
                    <span>📡 CẢM BIẾN & TƯ THẾ CÔNG THÁI HỌC</span>
                    <span id="lampIpText" style="font-size: 0.75rem; color: var(--text-sub);">IP: --</span>
                </div>
                <div class="stat-grid">
                    <div class="stat-box">
                        <div class="stat-label">Khoảng cách ToF</div>
                        <div class="stat-val" id="valDist">-- <span>cm</span></div>
                    </div>
                    <div class="stat-box">
                        <div class="stat-label">Độ sáng Lux</div>
                        <div class="stat-val" id="valLux">-- <span>lux</span></div>
                    </div>
                    <div class="stat-box">
                        <div class="stat-label">Nhiệt độ</div>
                        <div class="stat-val" id="valTemp">-- <span>°C</span></div>
                    </div>
                    <div class="stat-box">
                        <div class="stat-label">Độ ẩm</div>
                        <div class="stat-val" id="valHum">-- <span>%</span></div>
                    </div>
                </div>
                <div id="postureBanner" class="posture-banner posture-ok">
                    Đang đồng bộ dữ liệu...
                </div>
            </div>

            <!-- Card 2: Điều Khiển Chiếu Sáng -->
            <div class="card">
                <div class="card-header">
                    <span>💡 ĐIỀU KHIỂN ĐÈN BÀN</span>
                    <button id="btnPower" class="btn btn-power" onclick="togglePower()">Nguồn: TẮT</button>
                </div>
                <div class="control-row">
                    <label><span>Độ Sáng (PWM Gamma 2.2)</span><span id="valBrText">0%</span></label>
                    <input type="range" id="sliderBr" min="0" max="100" value="0" oninput="onSlideChange()">
                </div>
                <div class="control-row">
                    <label><span>Nhiệt Độ Màu (CCT Dual-LED)</span><span id="valCctText">4000K</span></label>
                    <input type="range" id="sliderCct" min="2700" max="6500" step="100" value="4000" oninput="onSlideChange()">
                </div>
                <div style="font-size: 0.8rem; color: var(--text-sub); margin-bottom: 8px;">Preset Công Thái Học:</div>
                <div class="btn-group">
                    <button class="btn" onclick="applyPreset(100, 5000, 0)">📖 Học Tập</button>
                    <button class="btn" onclick="applyPreset(70, 4000, 1)">💻 Làm Việc</button>
                    <button class="btn" onclick="applyPreset(50, 3000, 2)">📚 Đọc Sách</button>
                    <button class="btn" onclick="applyPreset(20, 2700, 3)">🌙 Ban Đêm</button>
                    <button class="btn" onclick="triggerChime()">🔔 Test Loa</button>
                </div>
            </div>
        </div>

        <div class="card">
            <div class="card-header">
                <span>⚡ TRẠNG THÁI NGUỒN PIN & HỆ THỐNG</span>
                <span id="pinText" style="font-size: 0.8rem; color: var(--accent);">Nguồn Trực Tiếp DC</span>
            </div>
            <div style="display: flex; gap: 20px; align-items: center; flex-wrap: wrap;">
                <div>Pin Li-ion: <strong id="valBatSoc" style="font-size: 1.2rem; color: #34d399;">100%</strong> (<span id="valBatV">4.10</span>V)</div>
                <div>Hiện diện PIR: <strong id="valPir">Không có người</strong></div>
                <div>Cảnh báo học >45m: <strong id="valOverdue" style="color: #34d399;">Bình thường</strong></div>
            </div>
        </div>

        <div class="footer">
            Smart Desk Lamp AI © 2026 • Local LAN Hub at <span id="hubIpText">127.0.0.1</span>:8080 • Zero-Config Auto Handshake
        </div>
    </div>

    <script>
        let currentPower = 0;
        let isSliding = false;

        async function fetchStatus() {
            try {
                const res = await fetch('/api/status');
                const data = await res.json();
                
                // Update Connection Badge
                const badge = document.getElementById('statusBadge');
                const lampIp = document.getElementById('lampIpText');
                if (data.is_connected) {
                    badge.className = "badge badge-online";
                    badge.innerHTML = `<span style="font-size: 1.2rem;">●</span> Đã Kết Nối (${data.lamp_ip})`;
                    lampIp.innerText = `IP: ${data.lamp_ip}`;
                } else {
                    badge.className = "badge badge-offline";
                    badge.innerHTML = `<span style="font-size: 1.2rem;">●</span> Đang Tìm Kiếm Đèn...`;
                    lampIp.innerText = `IP: Tìm kiếm...`;
                }

                // Update Telemetry
                const t = data.telemetry;
                document.getElementById('valDist').innerHTML = `${t.distance_cm.toFixed(1)} <span>cm</span>`;
                document.getElementById('valLux').innerHTML = `${t.lux.toFixed(0)} <span>lux</span>`;
                document.getElementById('valTemp').innerHTML = `${t.temperature.toFixed(1)} <span>°C</span>`;
                document.getElementById('valHum').innerHTML = `${t.humidity.toFixed(0)} <span>%</span>`;
                
                // Posture Banner
                const pb = document.getElementById('postureBanner');
                pb.innerText = t.posture_status;
                if (t.distance_cm < 25.0 && t.presence) {
                    pb.className = "posture-banner posture-warn";
                } else {
                    pb.className = "posture-banner posture-ok";
                }

                // Battery & System
                document.getElementById('valBatSoc').innerText = `${t.battery_soc}%`;
                document.getElementById('valBatV').innerText = t.battery_volts.toFixed(2);
                document.getElementById('valPir').innerText = t.presence ? "Phát hiện có người" : "Bàn trống";
                document.getElementById('valOverdue').innerText = t.overdue ? "CẦN NGHỈ NGƠI (>45m)!" : "Bình thường";
                document.getElementById('valOverdue').style.color = t.overdue ? "#f87171" : "#34d399";

                // Lamp controls (only update if not currently dragging slider)
                if (!isSliding) {
                    currentPower = t.lamp_power > 0 || t.brightness > 0 ? 1 : 0;
                    const pBtn = document.getElementById('btnPower');
                    if (currentPower) {
                        pBtn.className = "btn btn-power active";
                        pBtn.innerText = "Nguồn: BẬT";
                    } else {
                        pBtn.className = "btn btn-power";
                        pBtn.innerText = "Nguồn: TẮT";
                    }
                    document.getElementById('sliderBr').value = t.brightness;
                    document.getElementById('valBrText').innerText = `${t.brightness}%`;
                    document.getElementById('sliderCct').value = t.cct;
                    document.getElementById('valCctText').innerText = `${t.cct}K`;
                }

            } catch (err) {
                console.error("Sync error:", err);
            }
        }

        function onSlideChange() {
            isSliding = true;
            const br = parseInt(document.getElementById('sliderBr').value);
            const cct = parseInt(document.getElementById('sliderCct').value);
            document.getElementById('valBrText').innerText = `${br}%`;
            document.getElementById('valCctText').innerText = `${cct}K`;
            currentPower = br > 0 ? 1 : 0;
            sendControl(currentPower, br, cct, 0);
            setTimeout(() => { isSliding = false; }, 800);
        }

        function togglePower() {
            currentPower = currentPower ? 0 : 1;
            const br = currentPower ? 80 : 0;
            const cct = parseInt(document.getElementById('sliderCct').value);
            document.getElementById('sliderBr').value = br;
            document.getElementById('valBrText').innerText = `${br}%`;
            sendControl(currentPower, br, cct, 0);
        }

        function applyPreset(br, cct, mode) {
            currentPower = 1;
            document.getElementById('sliderBr').value = br;
            document.getElementById('valBrText').innerText = `${br}%`;
            document.getElementById('sliderCct').value = cct;
            document.getElementById('valCctText').innerText = `${cct}K`;
            sendControl(1, br, cct, mode);
        }

        async function sendControl(pwr, br, cct, md) {
            try {
                await fetch('/api/control', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ power: pwr, brightness: br, cct: cct, mode: md })
                });
            } catch (e) {
                console.error("Control error:", e);
            }
        }

        async function triggerChime() {
            try {
                await fetch('/api/chime', { method: 'POST' });
            } catch (e) {
                console.error("Chime error:", e);
            }
        }

        setInterval(fetchStatus, 500); // 2 FPS Dashboard Telemetry Sync
        fetchStatus();
    </script>
</body>
</html>
"""


class LocalHubRequestHandler(BaseHTTPRequestHandler):
    """Handles REST API and UI requests."""
    lan_mgr = None

    def log_message(self, format, *args):
        # Silence routine HTTP polling logs to keep terminal clean
        return

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/" or url.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(DASHBOARD_HTML.encode('utf-8'))

        elif url.path == "/api/status":
            with g_lock:
                resp = json.dumps(g_lamp_state).encode('utf-8')
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp)

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length).decode('utf-8') if length > 0 else ""

        if url.path == "/api/control":
            try:
                data = json.loads(body)
                pwr = data.get("power", 1)
                br = data.get("brightness", 80)
                cct = data.get("cct", 4000)
                md = data.get("mode", 0)
                cmd = f"[SET_LAMP:{pwr}:{br}:{cct}:{md}]"
                if self.lan_mgr:
                    self.lan_mgr.send_lamp_command(cmd)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')
            except Exception as e:
                self.send_response(400)
                self.end_headers()

        elif url.path == "/api/chime":
            if self.lan_mgr:
                self.lan_mgr.send_lamp_command("PLAY_CHIME")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"chime_triggered"}')

        else:
            self.send_response(404)
            self.end_headers()


def main():
    print("*" * 68)
    print("      💡 SMART DESK LAMP — 1-CLICK LOCAL PC SERVER & AUTO LAN HUB")
    print("*" * 68)

    local_ip = get_local_lan_ip()
    print(f"[SERVER] Local PC IP Address detected: {local_ip}")
    print(f"[SERVER] Starting UDP Auto-Discovery & Telemetry Receiver on port {UDP_DISCOVERY_PORT}...")

    # Initialize LAN Manager
    lan_mgr = LanDiscoveryManager()
    LocalHubRequestHandler.lan_mgr = lan_mgr

    # Start UDP listener thread
    t_listener = threading.Thread(target=udp_telemetry_listener, args=(lan_mgr,), daemon=True)
    t_listener.start()

    # Start UDP discovery broadcaster thread
    t_discovery = threading.Thread(target=lan_mgr.discovery_worker, daemon=True)
    t_discovery.start()

    # Start Web Dashboard HTTP Server
    server_address = ('0.0.0.0', HTTP_PORT)
    httpd = HTTPServer(server_address, LocalHubRequestHandler)
    dashboard_url = f"http://localhost:{HTTP_PORT}"
    print(f"[SERVER] Web Control Dashboard ONLINE at: {dashboard_url} (or http://{local_ip}:{HTTP_PORT})")
    print("[SERVER] Opening Control Dashboard in default web browser...")

    try:
        webbrowser.open(dashboard_url)
    except Exception:
        pass

    print("[SERVER] Server is running smoothly! Press Ctrl+C in this terminal to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down cleanly. Goodbye!")
        httpd.server_close()


if __name__ == "__main__":
    main()
