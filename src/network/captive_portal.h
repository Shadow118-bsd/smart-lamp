#pragma once

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <DNSServer.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <esp_wifi.h>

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

enum WifiProvisionState {
    WIFI_PROV_IDLE = 0,
    WIFI_PROV_CONNECTING,
    WIFI_PROV_SUCCESS,
    WIFI_PROV_FAILED
};

static DNSServer s_dns_server;
static bool s_dns_active = false;
static bool s_wifi_reconnecting = false;
static unsigned long s_wifi_reconnect_start_ms = 0;
static unsigned long s_success_hold_until_ms = 0;
static String s_target_ssid = "";
static String s_target_pass = "";
static WifiProvisionState s_prov_state = WIFI_PROV_IDLE;
static String s_prov_msg = "";
static String s_prov_ip = "";

// Lightweight, Responsive Glassmorphic Wi-Fi Setup HTML (< 3KB)
static const char CAPTIVE_PORTAL_HTML[] PROGMEM = R"rawhtml(
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Cài Đặt Wi-Fi — Đèn Bàn Thông Minh</title>
    <style>
        :root { --bg: #0b0f19; --card: rgba(15, 23, 42, 0.94); --border: rgba(255,255,255,0.12); --primary: #38bdf8; --text: #f8fafc; --muted: #94a3b8; --success: #34d399; --danger: #f87171; }
        * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
        html { height: auto; overflow-y: auto; -webkit-overflow-scrolling: touch; }
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); min-height: 100%; padding: 20px 16px; overflow-wrap: break-word; touch-action: pan-y; -webkit-overflow-scrolling: touch; }
        .box { width: 100%; max-width: 420px; margin: 12px auto; background: var(--card); border: 1px solid var(--border); border-radius: 20px; padding: 24px; box-shadow: 0 12px 40px rgba(0,0,0,0.5); touch-action: pan-y; }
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
        .lan-box { display: none; margin-top: 14px; padding: 14px; border-radius: 14px; background: rgba(52,211,153,0.08); border: 1px solid rgba(52,211,153,0.3); text-align: center; }
        .lan-url { font-family: monospace; font-size: 14px; font-weight: 700; color: var(--primary); background: rgba(15,23,42,0.85); padding: 8px 10px; border-radius: 8px; margin: 6px 0; word-break: break-all; }
        .btn-go { background: linear-gradient(135deg, #059669, #34d399); color: #022c22; margin-top: 10px; }
    </style>
</head>
<body>
    <div class="box">
        <h1>CÀI ĐẶT WI-FI CHO ĐÈN</h1>
        <div class="sub">Kết nối đèn vào mạng Wi-Fi gia đình</div>
        <div id="status-msg" class="msg"></div>
        <div id="lan-box" class="lan-box">
            <div style="font-size:12px; color:#94a3b8; margin-bottom:4px;">Địa chỉ điều khiển khi chuyển về Wi-Fi nhà:</div>
            <div class="lan-url" id="lan-mdns">http://smartlamp.local</div>
            <div class="lan-url" id="lan-ip">http://192.168.1.x</div>
            <button type="button" class="btn btn-scan" onclick="copyLanIp()">Sao chép địa chỉ IP đèn</button>
            <button type="button" class="btn btn-go" onclick="goDashboard()">MỞ ĐIỀU KHIỂN ĐÈN NGAY</button>
            <div id="redir-note" style="font-size:11px; color:#94a3b8; margin-top:8px;">Tự chuyển sang giao diện điều khiển sau 3s...</div>
        </div>

        <form id="wifi-form" onsubmit="saveWifi(event)">
            <div class="group">
                <label>1. Chọn Mạng Wi-Fi (SSID)</label>
                <select id="ssid-select" onchange="onSsidSelected(this.value)">
                    <option value="">-- Đang quét mạng... --</option>
                </select>
                <button type="button" class="btn btn-scan" onclick="scanWifi()">Quét lại mạng Wi-Fi</button>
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
            <a href="/" style="display:block; text-align:center; text-decoration:none; margin-top:10px; padding:10px; border-radius:12px; background:rgba(255,255,255,0.06); border:1px solid var(--border); color:#e2e8f0; font-size:13px; font-weight:600;">Bỏ qua — Điều khiển đèn ngay</a>
        </form>

        <div class="tip">
            <strong>Lưu ý:</strong> Đèn sử dụng băng tần <strong>2.4GHz</strong>. Sau khi bấm lưu, đèn sẽ xác thực và kết nối vào mạng Wi-Fi của bạn.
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
                const data = await res.json();
                if (data && data.scanning) {
                    setTimeout(scanWifi, 700);
                    return;
                }
                const list = Array.isArray(data) ? data : (data.networks || []);
                if (!list || list.length === 0) {
                    sel.innerHTML = '<option value="">Không tìm thấy mạng 2.4GHz nào</option>';
                    return;
                }
                sel.innerHTML = '<option value="">-- Chọn mạng Wi-Fi của bạn --</option>';
                list.forEach(w => {
                    const opt = document.createElement('option');
                    opt.value = w.ssid;
                    opt.innerText = `${w.ssid} (${w.rssi} dBm)${w.secure ? ' [WPA]' : ''}`;
                    sel.appendChild(opt);
                });
                const optOther = document.createElement('option');
                optOther.value = "__OTHER__";
                optOther.innerText = "+ Nhập tên mạng khác...";
                sel.appendChild(optOther);
            } catch (e) {
                sel.innerHTML = '<option value="">Lỗi khi quét mạng (thử lại)</option>';
            }
        }

        function onSsidSelected(val) {
            const grp = document.getElementById('custom-ssid-group');
            grp.style.display = (val === '__OTHER__') ? 'block' : 'none';
        }

        function resetBtn() {
            const btn = document.getElementById('submit-btn');
            btn.disabled = false;
            btn.innerText = "LƯU & KẾT NỐI ĐÈN";
        }

        let g_verified_ip = "";
        let g_redir_timer = null;

        function goDashboard() {
            if (g_redir_timer) clearInterval(g_redir_timer);
            window.location.href = "/";
        }

        function copyLanIp() {
            const url = g_verified_ip ? `http://${g_verified_ip}` : "http://smartlamp.local";
            if (navigator.clipboard) {
                navigator.clipboard.writeText(url).then(() => showMsg("Đã sao chép: " + url, false));
            } else {
                prompt("Sao chép địa chỉ này để mở khi chuyển về Wi-Fi nhà:", url);
            }
        }

        function startDashboardRedirect(ip) {
            g_verified_ip = ip || "";
            const box = document.getElementById('lan-box');
            document.getElementById('lan-ip').innerText = ip ? `http://${ip}` : "http://smartlamp.local";
            box.style.display = 'block';
            document.getElementById('wifi-form').style.display = 'none';
            let sec = 3;
            const note = document.getElementById('redir-note');
            g_redir_timer = setInterval(() => {
                sec--;
                if (sec <= 0) {
                    clearInterval(g_redir_timer);
                    window.location.href = "/";
                } else {
                    note.innerText = `Tự chuyển sang giao diện điều khiển sau ${sec}s...`;
                }
            }, 1000);
        }

        async function pollWifiStatus(ssid, attempt, netErrs) {
            if (attempt > 22) {
                showMsg("Hết thời gian kiểm tra kết nối! Vui lòng kiểm tra lại mật khẩu và thử lại.", true);
                resetBtn();
                return;
            }
            try {
                const res = await fetch('/api/wifi/status');
                const d = await res.json();
                if (d.state === "SUCCESS") {
                    showMsg(`Đã kết nối "${d.ssid || ssid}" thành công! Đang chuyển sang bảng điều khiển đèn...`, false);
                    document.getElementById('submit-btn').innerText = "ĐÃ KẾT NỐI THÀNH CÔNG";
                    startDashboardRedirect(d.ip);
                    return;
                }
                if (d.state === "FAILED") {
                    showMsg(d.message || "Sai mật khẩu hoặc không thể kết nối Wi-Fi!", true);
                    resetBtn();
                    return;
                }
                const sec = d.elapsed_s !== undefined ? d.elapsed_s : attempt;
                showMsg(`Đang xác thực & kết nối "${ssid}"... (${sec}s / 15s)`, false);
                setTimeout(() => pollWifiStatus(ssid, attempt + 1, 0), 1000);
            } catch (err) {
                if (netErrs < 6) {
                    showMsg(`Đèn đang thử kết nối "${ssid}"... (${attempt}s)`, false);
                    setTimeout(() => pollWifiStatus(ssid, attempt + 1, netErrs + 1), 1000);
                } else {
                    showMsg("Mất kết nối tạm thời khi đèn đổi kênh Wi-Fi. Hãy nhìn góc trên OLED: hiện 'W' là thành công, hiện '!' là sai mật khẩu (kết nối lại SmartLamp-AI để nhập lại).", true);
                    resetBtn();
                }
            }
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
            if (pass.length > 0 && pass.length < 8) {
                showMsg("Mật khẩu Wi-Fi WPA phải có ít nhất 8 ký tự!", true);
                return;
            }

            const btn = document.getElementById('submit-btn');
            btn.disabled = true;
            btn.innerText = "Đang kiểm tra kết nối...";
            showMsg(`Đang gửi thông tin & kiểm tra mật khẩu cho "${ssid}"...`, false);

            try {
                const res = await fetch(`/api/wifi/save?ssid=${encodeURIComponent(ssid)}&pass=${encodeURIComponent(pass)}`);
                const d = await res.json();
                if (d.status === "CONNECTING" || d.status === "OK") {
                    setTimeout(() => pollWifiStatus(ssid, 1, 0), 1000);
                } else {
                    showMsg(d.message || "Không thể bắt đầu kết nối", true);
                    resetBtn();
                }
            } catch(err) {
                showMsg("Không thể gửi yêu cầu tới đèn. Kiểm tra kết nối tới SmartLamp-AI và thử lại!", true);
                resetBtn();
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

// Verified Home Wi-Fi Snapshot (defined in main.cpp)
extern bool g_home_wifi_ok;
extern IPAddress g_home_wifi_ip;
extern String g_home_wifi_ssid;

inline void capture_home_wifi_snapshot() {
    if (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0)) {
        g_home_wifi_ok = true;
        g_home_wifi_ip = WiFi.localIP();
        g_home_wifi_ssid = WiFi.SSID();
    }
}

inline bool has_verified_home_wifi() {
    return (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0)) || g_home_wifi_ok;
}

inline String get_home_wifi_ssid() {
    if (WiFi.status() == WL_CONNECTED && WiFi.SSID().length() > 0) return WiFi.SSID();
    return g_home_wifi_ssid;
}

inline String get_home_wifi_ip() {
    if (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0)) {
        return WiFi.localIP().toString();
    }
    return (g_home_wifi_ip != IPAddress(0, 0, 0, 0)) ? g_home_wifi_ip.toString() : "";
}

// -------------------------------------------------------------
// DNS Server & Clean SoftAP DHCP Provisioning
// -------------------------------------------------------------
inline void ensure_clean_softap_dhcp() {
    // Snapshot verified Home Wi-Fi state so Captive Portal routes cleanly to / or /wifi.
    capture_home_wifi_snapshot();

    // CRITICAL ESP32-S3 (arduino-esp32 v2.0.17) DISCOVERY:
    // Switching WIFI_AP_STA -> WIFI_AP at runtime kills the SoftAP RF beacon completely!
    // SoftAP 'SmartLamp-AI' is ALREADY started cleanly on a quiet rail in setup() (~86% RSSI)
    // with DHCPS active. Only re-initialize AP if it is actually offline!
    WiFi.persistent(false);
    if ((WiFi.getMode() & WIFI_MODE_AP) == 0 || WiFi.softAPIP() == IPAddress(0, 0, 0, 0)) {
        IPAddress apIp(192, 168, 4, 1);
        IPAddress apMask(255, 255, 255, 0);
        WiFi.mode(WIFI_AP_STA);
        delay(80);
        WiFi.softAPConfig(apIp, apIp, apMask);
        WiFi.softAP("SmartLamp-AI", "12345678", 1, 0, 4);
        delay(150);
        WiFi.setTxPower(WIFI_POWER_8_5dBm);
    }
    esp_wifi_set_ps(WIFI_PS_NONE);
    WiFi.setSleep(false);
    Serial.printf("[CAPTIVE_PORTAL] SoftAP DHCP READY (non-disruptive): mode=%d, SSID='%s', IP=%s (Ch %d, TxPwr=%d, HomeWiFi=%s)\n",
                  (int)WiFi.getMode(),
                  WiFi.softAPSSID().c_str(),
                  WiFi.softAPIP().toString().c_str(), WiFi.channel(),
                  (int)WiFi.getTxPower(),
                  g_home_wifi_ok ? "YES" : "NO");
}

inline void start_captive_portal_dns(IPAddress apIp = IPAddress(192, 168, 4, 1)) {
    s_dns_server.stop();
    s_dns_server.setErrorReplyCode(DNSReplyCode::NoError);
    s_dns_active = s_dns_server.start(53, "*", apIp);
    if (s_dns_active) {
        Serial.println(F("[CAPTIVE_PORTAL] DNS Server started on port 53 (Wildcard * -> 192.168.4.1)"));
    }
}

inline void stop_captive_portal_dns() {
    if (s_dns_active) {
        s_dns_server.stop();
        s_dns_active = false;
        Serial.println(F("[CAPTIVE_PORTAL] DNS Server stopped (STA Wi-Fi connected)."));
    }
}

inline bool is_captive_portal_dns_active() {
    return s_dns_active;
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
    // Universal 1-QR Smart Auto-Routing:
    // - If lamp ALREADY has verified Home Wi-Fi -> jump straight to Lamp Control & Live Sensors (/)
    // - If lamp does NOT have Home Wi-Fi yet -> open Wi-Fi Provisioning page (/wifi)
    if (has_verified_home_wifi()) {
        server->sendHeader("Location", "http://192.168.4.1/", true);
    } else {
        server->sendHeader("Location", "http://192.168.4.1/wifi", true);
    }
    server->send(302, "text/plain", "");
}

inline void handle_api_wifi_scan(WebServer* server) {
    // Enable STA interface on-demand if QR mode isolated radio into pure WIFI_AP
    if (WiFi.getMode() == WIFI_AP) {
        WiFi.mode(WIFI_AP_STA);
        WiFi.setTxPower(WIFI_POWER_8_5dBm);
        esp_wifi_set_ps(WIFI_PS_NONE);
    }
    // Non-blocking async scan prevents 1.5-3s loop()/OLED freeze and sudden RF rail droop
    int n = WiFi.scanComplete();
    if (n == WIFI_SCAN_FAILED) {
        WiFi.scanNetworks(true, true); // Start async scan (include hidden=true)
        server->sendHeader("Access-Control-Allow-Origin", "*");
        server->send(200, "application/json", "{\"scanning\":true,\"networks\":[]}");
        return;
    }
    if (n == WIFI_SCAN_RUNNING) {
        server->sendHeader("Access-Control-Allow-Origin", "*");
        server->send(200, "application/json", "{\"scanning\":true,\"networks\":[]}");
        return;
    }

    String json = "[";
    for (int i = 0; i < n; i++) {
        if (i > 0) json += ",";
        String raw_ssid = WiFi.SSID(i);
        raw_ssid.replace("\\", "\\\\");
        raw_ssid.replace("\"", "\\\"");
        json += "{\"ssid\":\"" + raw_ssid + "\",";
        json += "\"rssi\":" + String(WiFi.RSSI(i)) + ",";
        json += "\"secure\":" + String((WiFi.encryptionType(i) != WIFI_AUTH_OPEN) ? "true" : "false") + "}";
    }
    json += "]";
    WiFi.scanDelete(); // Immediately free scan results from DRAM
    server->sendHeader("Access-Control-Allow-Origin", "*");
    server->send(200, "application/json", json);
}

inline String escape_json_str(const String& s) {
    String out = s;
    out.replace("\\", "\\\\");
    out.replace("\"", "\\\"");
    return out;
}

inline void handle_api_wifi_save(WebServer* server) {
    String ssid = "";
    String pass = "";

    if (server->hasArg("ssid")) ssid = server->arg("ssid");
    if (server->hasArg("pass")) pass = server->arg("pass");

    ssid.trim();
    // Do not trim pass spaces if intentional, only reject invalid WPA length (1..7 chars)
    if (ssid.length() == 0) {
        server->sendHeader("Access-Control-Allow-Origin", "*");
        server->send(400, "application/json", "{\"status\":\"ERROR\",\"message\":\"Tên Wi-Fi (SSID) không được để trống!\"}");
        return;
    }
    if (pass.length() > 0 && pass.length() < 8) {
        server->sendHeader("Access-Control-Allow-Origin", "*");
        server->send(400, "application/json", "{\"status\":\"ERROR\",\"message\":\"Mật khẩu Wi-Fi WPA phải có ít nhất 8 ký tự!\"}");
        return;
    }

    // IMPORTANT: Do NOT commit to NVS until ESP32 actually connects and receives a valid DHCP IP!
    s_target_ssid = ssid;
    s_target_pass = pass;
    s_wifi_reconnecting = true;
    s_wifi_reconnect_start_ms = millis();
    s_success_hold_until_ms = 0;
    s_prov_state = WIFI_PROV_CONNECTING;
    s_prov_msg = "Đang thử kết nối vào Wi-Fi...";
    s_prov_ip = "";

    server->sendHeader("Access-Control-Allow-Origin", "*");
    server->send(200, "application/json", "{\"status\":\"CONNECTING\",\"message\":\"Đang xác thực mật khẩu và kết nối Wi-Fi...\"}");
}

inline void handle_api_wifi_status(WebServer* server) {
    const char* state_str = "IDLE";
    if (s_prov_state == WIFI_PROV_CONNECTING) state_str = "CONNECTING";
    else if (s_prov_state == WIFI_PROV_SUCCESS) state_str = "SUCCESS";
    else if (s_prov_state == WIFI_PROV_FAILED) state_str = "FAILED";

    unsigned long elapsed_s = s_wifi_reconnecting ? ((millis() - s_wifi_reconnect_start_ms) / 1000UL) : 0;
    String json = "{\"state\":\"" + String(state_str) +
                  "\",\"ssid\":\"" + escape_json_str(s_target_ssid) +
                  "\",\"ip\":\"" + escape_json_str(s_prov_ip) +
                  "\",\"elapsed_s\":" + String(elapsed_s) +
                  ",\"message\":\"" + escape_json_str(s_prov_msg) + "\"}";

    server->sendHeader("Access-Control-Allow-Origin", "*");
    server->sendHeader("Cache-Control", "no-cache, no-store, must-revalidate");
    server->send(200, "application/json", json);
}

// Register all captive portal routes onto the active WebServer instance
inline void register_captive_portal_routes(WebServer* server) {
    // 1. Direct Web Setup endpoints
    server->on("/wifi", HTTP_GET, [server]() { handle_captive_portal_page(server); });
    server->on("/setup", HTTP_GET, [server]() { handle_captive_portal_page(server); });
    server->on("/api/wifi/scan", HTTP_GET, [server]() { handle_api_wifi_scan(server); });
    server->on("/api/wifi/save", HTTP_GET, [server]() { handle_api_wifi_save(server); });
    server->on("/api/wifi/save", HTTP_POST, [server]() { handle_api_wifi_save(server); });
    server->on("/api/wifi/status", HTTP_GET, [server]() { handle_api_wifi_status(server); });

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

inline bool is_wifi_reconnecting() {
    return s_wifi_reconnecting || (s_success_hold_until_ms > 0);
}

// Wi-Fi Connection State Machine Check (Call in loop, 100% non-blocking)
// Returns true after a verified STA connection succeeds and phone had 4s to read the SUCCESS response
inline bool update_wifi_reconnect_state() {
    // Allow phone 4s to poll /api/wifi/status = SUCCESS before closing DNS & QR screen
    if (s_success_hold_until_ms > 0) {
        if (millis() >= s_success_hold_until_ms) {
            s_success_hold_until_ms = 0;
            stop_captive_portal_dns();
            return true;
        }
        return false;
    }

    if (!s_wifi_reconnecting) return false;

    unsigned long elapsed = millis() - s_wifi_reconnect_start_ms;

    // Step 1: Disconnect old STA cleanly at 200ms without blocking loop()
    static bool s_disconnect_called = false;
    static bool s_begin_called = false;
    if (elapsed > 200 && !s_disconnect_called) {
        s_disconnect_called = true;
        Serial.printf("[CAPTIVE_PORTAL] Preparing reconnect to '%s'...\n", s_target_ssid.c_str());
        WiFi.disconnect();
    }

    // Step 2: Ensure STA interface is enabled & trigger WiFi.begin once at 260ms
    if (elapsed > 260 && !s_begin_called) {
        s_begin_called = true;
        if (WiFi.getMode() == WIFI_AP) {
            WiFi.mode(WIFI_AP_STA);
            WiFi.setTxPower(WIFI_POWER_8_5dBm);
            esp_wifi_set_ps(WIFI_PS_NONE);
        }
        Serial.printf("[CAPTIVE_PORTAL] Verifying credentials for '%s'...\n", s_target_ssid.c_str());
        WiFi.begin(s_target_ssid.c_str(), s_target_pass.c_str());
    }

    wl_status_t st = WiFi.status();
    if (s_begin_called && st == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0)) {
        // VERIFIED! Only NOW commit credentials to NVS Flash & restart mDNS on new LAN
        store_wifi_credentials(s_target_ssid, s_target_pass);
        capture_home_wifi_snapshot();
        s_prov_ip = WiFi.localIP().toString();
        s_prov_state = WIFI_PROV_SUCCESS;
        s_prov_msg = "Kết nối Wi-Fi thành công!";
        MDNS.end();
        if (MDNS.begin("smartlamp")) {
            MDNS.addService("http", "tcp", 80);
            Serial.println(F("[mDNS] Re-registered http://smartlamp.local on new Wi-Fi LAN!"));
        }
        Serial.printf("[CAPTIVE_PORTAL] VERIFIED SUCCESS! Connected to '%s'! IP: %s\n",
                      s_target_ssid.c_str(), s_prov_ip.c_str());
        s_wifi_reconnecting = false;
        s_disconnect_called = false;
        s_begin_called = false;
        s_success_hold_until_ms = millis() + 6000;
        return false;
    }

    // Early explicit auth/SSID failure detection (after >3.5s) or 15s timeout -> DO NOT save to NVS!
    bool explicit_auth_fail = (s_begin_called && elapsed > 3500 && st == WL_CONNECT_FAILED);
    bool explicit_no_ssid   = (s_begin_called && elapsed > 5000 && st == WL_NO_SSID_AVAIL);
    bool timed_out          = (elapsed > 15000);

    if (explicit_auth_fail || explicit_no_ssid || timed_out) {
        if (explicit_no_ssid) {
            s_prov_msg = "Không tìm thấy mạng Wi-Fi (chỉ hỗ trợ băng tần 2.4GHz)!";
        } else if (explicit_auth_fail) {
            s_prov_msg = "Sai mật khẩu Wi-Fi! Vui lòng nhập lại.";
        } else {
            s_prov_msg = "Kết nối thất bại (15s) — Sai mật khẩu hoặc mạng không phản hồi!";
        }
        s_prov_state = WIFI_PROV_FAILED;
        s_prov_ip = "";
        Serial.printf("[CAPTIVE_PORTAL] VERIFY FAILED (%s) for '%s'. Credentials NOT saved. Reverting to SoftAP standalone!\n",
                      s_prov_msg.c_str(), s_target_ssid.c_str());
        s_wifi_reconnecting = false;
        s_disconnect_called = false;
        s_begin_called = false;
        ensure_clean_softap_dhcp();
        start_captive_portal_dns();
    }
    return false;
}
