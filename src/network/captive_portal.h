#pragma once

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <DNSServer.h>
#include <Preferences.h>

/*
 * ======================================================================================
 *   SMART DESK LAMP — CAPTIVE PORTAL & WI-FI PROVISIONING SUBSYSTEM
 *   - DNS Server (Port 53) redirects all domains to 192.168.4.1 (SoftAP)
 *   - Automatic OS captive portal detection (Android, iOS, Windows)
 *   - Fast Wi-Fi scanner and Flash NVS persistence (Preferences)
 *   - Fallback timeout (15s): Reverts to SoftAP if connection fails
 *   - Zero QR code on OLED: Intended for fixed physical sticker scan
 * ======================================================================================
 */

static DNSServer s_dns_server;
static bool s_dns_active = false;
static bool s_wifi_reconnecting = false;
static unsigned long s_wifi_reconnect_start_ms = 0;
static String s_target_ssid = "";
static String s_target_pass = "";

// Lightweight, Responsive Glassmorphic Wi-Fi Setup HTML (< 3KB)
static const char CAPTIVE_PORTAL_HTML[] PROGMEM = R"rawhtml(
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Cài Đặt Wi-Fi — Đèn Bàn AI</title>
    <style>
        :root { --bg: #0b0f19; --card: rgba(255,255,255,0.06); --border: rgba(255,255,255,0.12); --primary: #38bdf8; --text: #f8fafc; --muted: #94a3b8; --success: #34d399; --danger: #f87171; }
        * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); min-height: 100vh; padding: 20px 16px; display: flex; justify-content: center; align-items: center; }
        .box { width: 100%; max-width: 420px; background: var(--card); border: 1px solid var(--border); border-radius: 20px; padding: 24px; backdrop-filter: blur(16px); box-shadow: 0 12px 40px rgba(0,0,0,0.5); }
        .logo { font-size: 28px; text-align: center; margin-bottom: 6px; }
        h1 { font-size: 19px; text-align: center; font-weight: 800; letter-spacing: 0.5px; margin-bottom: 4px; }
        .sub { font-size: 12px; text-align: center; color: var(--muted); margin-bottom: 20px; }
        .group { margin-bottom: 16px; }
        label { display: block; font-size: 12px; font-weight: 700; color: var(--muted); margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.5px; }
        select, input[type="text"], input[type="password"] { width: 100%; padding: 12px 14px; background: rgba(15,23,42,0.8); border: 1px solid var(--border); border-radius: 12px; color: var(--text); font-size: 15px; outline: none; transition: border-color 0.2s; }
        select:focus, input:focus { border-color: var(--primary); }
        .btn { width: 100%; padding: 14px; border: none; border-radius: 14px; font-size: 15px; font-weight: 700; cursor: pointer; transition: all 0.2s; }
        .btn-primary { background: linear-gradient(135deg, #0284c7, #38bdf8); color: white; margin-top: 8px; box-shadow: 0 4px 16px rgba(56,189,248,0.35); }
        .btn-primary:active { transform: scale(0.98); }
        .btn-scan { background: rgba(255,255,255,0.06); border: 1px solid var(--border); color: var(--primary); font-size: 12px; padding: 8px; margin-top: 6px; }
        .tip { font-size: 11px; color: var(--muted); line-height: 1.5; margin-top: 18px; text-align: center; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 14px; }
        .msg { padding: 12px; border-radius: 10px; font-size: 13px; font-weight: 600; text-align: center; margin-bottom: 14px; display: none; }
        .msg-ok { background: rgba(52,211,153,0.15); color: var(--success); border: 1px solid rgba(52,211,153,0.3); }
        .msg-err { background: rgba(248,113,113,0.15); color: var(--danger); border: 1px solid rgba(248,113,113,0.3); }
    </style>
</head>
<body>
    <div class="box">
        <div class="logo">💡</div>
        <h1>CÀI ĐẶT WI-FI CHO ĐÈN</h1>
        <div class="sub">Kết nối đèn vào mạng Wi-Fi gia đình</div>
        <div id="status-msg" class="msg"></div>

        <form id="wifi-form" onsubmit="saveWifi(event)">
            <div class="group">
                <label>1. Chọn Mạng Wi-Fi (SSID)</label>
                <select id="ssid-select" onchange="onSsidSelected(this.value)">
                    <option value="">-- Đang quét mạng... --</option>
                </select>
                <button type="button" class="btn btn-scan" onclick="scanWifi()">🔄 Quét lại mạng Wi-Fi</button>
            </div>

            <div class="group" id="custom-ssid-group" style="display:none;">
                <label>Nhập Tên Wi-Fi Tùy Chọn</label>
                <input type="text" id="custom-ssid" placeholder="Nhập tên mạng (SSID)...">
            </div>

            <div class="group">
                <label>2. Mật Khẩu Wi-Fi</label>
                <input type="password" id="wifi-pass" placeholder="Nhập mật khẩu..." required>
            </div>

            <button type="submit" id="submit-btn" class="btn btn-primary">LƯU &amp; KẾT NỐI ĐÈN</button>
        </form>

        <div class="tip">
            📌 <strong>Lưu ý:</strong> Đèn sử dụng băng tần <strong>2.4GHz</strong>. Sau khi bấm lưu, đèn sẽ khởi động lại và kết nối vào mạng Wi-Fi của bạn.
        </div>
    </div>

    <script>
        function showMsg(txt, isErr) {
            const m = document.getElementById('status-msg');
            m.innerText = txt;
            m.className = isErr ? 'msg msg-err' : 'msg msg-ok';
            m.style.display = 'block';
        }

        async function scanWifi() {
            const sel = document.getElementById('ssid-select');
            sel.innerHTML = '<option value="">-- Đang quét mạng quanh đây... --</option>';
            try {
                const res = await fetch('/api/wifi/scan');
                const list = await res.json();
                if (!list || list.length === 0) {
                    sel.innerHTML = '<option value="">Không tìm thấy mạng 2.4GHz nào</option>';
                    return;
                }
                sel.innerHTML = '<option value="">-- Chọn mạng Wi-Fi của bạn --</option>';
                list.forEach(w => {
                    const opt = document.createElement('option');
                    opt.value = w.ssid;
                    opt.innerText = `${w.ssid} (${w.rssi} dBm)${w.secure ? ' 🔒' : ''}`;
                    sel.appendChild(opt);
                });
                const optOther = document.createElement('option');
                optOther.value = "__OTHER__";
                optOther.innerText = "➕ Nhập tên mạng khác...";
                sel.appendChild(optOther);
            } catch (e) {
                sel.innerHTML = '<option value="">Lỗi khi quét mạng (thử lại)</option>';
            }
        }

        function onSsidSelected(val) {
            const grp = document.getElementById('custom-ssid-group');
            grp.style.display = (val === '__OTHER__') ? 'block' : 'none';
        }

        async function saveWifi(e) {
            e.preventDefault();
            const sel = document.getElementById('ssid-select');
            let ssid = sel.value;
            if (ssid === '__OTHER__') {
                ssid = document.getElementById('custom-ssid').value.trim();
            }
            const pass = document.getElementById('wifi-pass').value;

            if (!ssid) {
                showMsg("Vui lòng chọn hoặc nhập tên mạng Wi-Fi!", true);
                return;
            }

            const btn = document.getElementById('submit-btn');
            btn.disabled = true;
            btn.innerText = "Đang lưu và kết nối...";
            showMsg("Đã gửi cấu hình! Đèn đang kết nối vào mạng...", false);

            try {
                const res = await fetch(`/api/wifi/save?ssid=${encodeURIComponent(ssid)}&pass=${encodeURIComponent(pass)}`);
                const d = await res.json();
                if (d.status === "OK") {
                    showMsg("✅ Cấu hình thành công! Đèn đang kết nối mạng nhà bạn. Bạn có thể đóng trang này.", false);
                } else {
                    showMsg("Có lỗi xảy ra: " + (d.message || "Thử lại"), true);
                    btn.disabled = false;
                    btn.innerText = "LƯU & KẾT NỐI ĐÈN";
                }
            } catch(err) {
                showMsg("✅ Đèn đang khởi động lại vào mạng mới!", false);
            }
        }

        window.onload = scanWifi;
    </script>
</body>
</html>
)rawhtml";

// -------------------------------------------------------------
// Preferences NVS Persistence Helper
// -------------------------------------------------------------
inline bool load_stored_wifi(String& outSsid, String& outPass) {
    Preferences prefs;
    if (!prefs.begin("lamp_wifi", true)) return false;
    outSsid = prefs.getString("ssid", "");
    outPass = prefs.getString("pass", "");
    prefs.end();
    return (outSsid.length() > 0);
}

inline void store_wifi_credentials(const String& ssid, const String& pass) {
    Preferences prefs;
    prefs.begin("lamp_wifi", false);
    prefs.putString("ssid", ssid);
    prefs.putString("pass", pass);
    prefs.putBool("configured", true);
    prefs.end();
    Serial.printf("[WIFI_NVS] Stored credentials for SSID: '%s'\n", ssid.c_str());
}

inline void clear_stored_wifi() {
    Preferences prefs;
    prefs.begin("lamp_wifi", false);
    prefs.clear();
    prefs.end();
    Serial.println(F("[WIFI_NVS] Cleared stored Wi-Fi credentials!"));
}

// -------------------------------------------------------------
// DNS Server & Captive Portal Routing
// -------------------------------------------------------------
inline void start_captive_portal_dns(IPAddress apIp = IPAddress(192, 168, 4, 1)) {
    s_dns_server.stop();
    s_dns_server.setErrorReplyCode(DNSReplyCode::NoError);
    s_dns_active = s_dns_server.start(53, "*", apIp);
    if (s_dns_active) {
        Serial.println(F("[CAPTIVE_PORTAL] DNS Server started on port 53 (Wildcard * -> 192.168.4.1)"));
    }
}

inline void process_captive_portal_dns() {
    if (s_dns_active) {
        s_dns_server.processNextRequest();
    }
}

inline void handle_captive_portal_page(WebServer* server) {
    server->sendHeader("Cache-Control", "no-cache, no-store, must-revalidate");
    server->sendHeader("Pragma", "no-cache");
    server->sendHeader("Expires", "-1");
    server->send_P(200, "text/html; charset=utf-8", CAPTIVE_PORTAL_HTML);
}

inline void handle_captive_portal_redirect(WebServer* server) {
    server->sendHeader("Location", "http://192.168.4.1/wifi", true);
    server->send(302, "text/plain", "");
}

inline void handle_api_wifi_scan(WebServer* server) {
    int n = WiFi.scanNetworks(false, true); // Fast async-safe scan
    String json = "[";
    for (int i = 0; i < n; i++) {
        if (i > 0) json += ",";
        json += "{\"ssid\":\"" + WiFi.SSID(i) + "\",";
        json += "\"rssi\":" + String(WiFi.RSSI(i)) + ",";
        json += "\"secure\":" + String((WiFi.encryptionType(i) != WIFI_AUTH_OPEN) ? "true" : "false") + "}";
    }
    json += "]";
    server->sendHeader("Access-Control-Allow-Origin", "*");
    server->send(200, "application/json", json);
}

inline void handle_api_wifi_save(WebServer* server) {
    String ssid = "";
    String pass = "";

    if (server->hasArg("ssid")) ssid = server->arg("ssid");
    if (server->hasArg("pass")) pass = server->arg("pass");

    ssid.trim();
    pass.trim();

    if (ssid.length() == 0) {
        server->send(400, "application/json", "{\"status\":\"ERROR\",\"message\":\"SSID cannot be empty\"}");
        return;
    }

    store_wifi_credentials(ssid, pass);
    s_target_ssid = ssid;
    s_target_pass = pass;
    s_wifi_reconnecting = true;
    s_wifi_reconnect_start_ms = millis();

    server->sendHeader("Access-Control-Allow-Origin", "*");
    server->send(200, "application/json", "{\"status\":\"OK\",\"message\":\"Credentials saved. Connecting...\"}");
}

// Register all captive portal routes onto the active WebServer instance
inline void register_captive_portal_routes(WebServer* server) {
    // 1. Direct Web Setup endpoints
    server->on("/wifi", HTTP_GET, [server]() { handle_captive_portal_page(server); });
    server->on("/setup", HTTP_GET, [server]() { handle_captive_portal_page(server); });
    server->on("/api/wifi/scan", HTTP_GET, [server]() { handle_api_wifi_scan(server); });
    server->on("/api/wifi/save", HTTP_GET, [server]() { handle_api_wifi_save(server); });
    server->on("/api/wifi/save", HTTP_POST, [server]() { handle_api_wifi_save(server); });

    // 2. Standard OS Captive Portal detection probes (Redirect to /wifi)
    server->on("/generate_204", [server]() { handle_captive_portal_redirect(server); });       // Android
    server->on("/gen_204", [server]() { handle_captive_portal_redirect(server); });            // Android alternate
    server->on("/hotspot-detect.html", [server]() { handle_captive_portal_redirect(server); });// Apple iOS / macOS
    server->on("/canonical.html", [server]() { handle_captive_portal_redirect(server); });     // Chrome OS
    server->on("/ncsi.txt", [server]() { handle_captive_portal_redirect(server); });           // Windows NCSI

    // 3. Fallback onNotFound: If client is on SoftAP and asks for unknown route, redirect to setup
    server->onNotFound([server]() {
        String host = server->hostHeader();
        if (host.indexOf("192.168.4.1") >= 0 || host.indexOf("smartlamp") < 0) {
            handle_captive_portal_redirect(server);
        } else {
            server->send(404, "text/plain", "Not Found");
        }
    });

    Serial.println(F("[CAPTIVE_PORTAL] Routes registered (Android/Apple/Windows Hotspot Detection Active)"));
}

// Wi-Fi Connection State Machine Check (Call in loop)
inline void update_wifi_reconnect_state() {
    if (!s_wifi_reconnecting) return;

    unsigned long elapsed = millis() - s_wifi_reconnect_start_ms;

    // Trigger WiFi.begin once at 200ms
    static bool s_begin_called = false;
    if (elapsed > 200 && !s_begin_called) {
        s_begin_called = true;
        Serial.printf("[CAPTIVE_PORTAL] Attempting connection to '%s'...\n", s_target_ssid.c_str());
        WiFi.disconnect();
        delay(50);
        WiFi.begin(s_target_ssid.c_str(), s_target_pass.c_str());
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.printf("[CAPTIVE_PORTAL] SUCCESS! Connected to '%s'! IP: %s\n",
                      s_target_ssid.c_str(), WiFi.localIP().toString().c_str());
        s_wifi_reconnecting = false;
        s_begin_called = false;
    } else if (elapsed > 15000) {
        // Fallback after 15 seconds timeout: Return to SoftAP mode for retry
        Serial.printf("[CAPTIVE_PORTAL] TIMEOUT (15s) connecting to '%s'. Reverting to SoftAP standalone!\n",
                      s_target_ssid.c_str());
        s_wifi_reconnecting = false;
        s_begin_called = false;
        start_captive_portal_dns();
    }
}
