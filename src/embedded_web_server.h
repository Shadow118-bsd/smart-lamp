#pragma once

#include <Arduino.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include "lighting_manager.h"
#include "sensors_manager.h"
#include "power_manager.h"
#include "network/captive_portal.h"

// Forward declarations of external hardware helpers in main.cpp
extern LightingManager lighting;
extern SensorsManager sensors;
extern PowerManager power;
extern bool g_speaker_online;
extern bool g_oled_online;
extern bool g_mic_online;
extern volatile int16_t g_mic_last_peak;
void play_startup_chime();
void play_boot_voice();

// Web Server instance listening on standard HTTP port 80
static WebServer s_server(80);
static bool s_web_server_started = false;

// Minified, Responsive, Glassmorphic HTML5 / CSS3 / ES6 Single Page App with Dual Audio Visualizer & Transcripts
static const char INDEX_HTML[] PROGMEM = R"rawhtml(
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Đèn Bàn Thông Minh AI</title>
    <style>
        :root {
            --bg: #0b0f19;
            --card-bg: rgba(255, 255, 255, 0.04);
            --card-border: rgba(255, 255, 255, 0.08);
            --primary: #38bdf8;
            --primary-glow: rgba(56, 189, 248, 0.25);
            --purple: #c084fc;
            --success: #34d399;
            --warning: #fbbf24;
            --danger: #f87171;
            --text-main: #f8fafc;
            --text-muted: #94a3b8;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background: var(--bg);
            color: var(--text-main);
            min-height: 100vh;
            padding: 16px;
            display: flex;
            justify-content: center;
        }
        .container {
            width: 100%;
            max-width: 560px;
            display: flex;
            flex-direction: column;
            gap: 16px;
        }
        .header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 12px 16px;
            background: var(--card-bg);
            border: 1px solid var(--card-border);
            border-radius: 16px;
            backdrop-filter: blur(12px);
        }
        .header h1 {
            font-size: 17px;
            font-weight: 700;
            display: flex;
            align-items: center;
            gap: 8px;
            letter-spacing: 0.5px;
        }
        .live-dot {
            width: 9px;
            height: 9px;
            background: var(--success);
            border-radius: 50%;
            box-shadow: 0 0 10px var(--success);
            animation: pulse 2s infinite;
        }
        @keyframes pulse {
            0% { transform: scale(0.95); opacity: 0.8; }
            50% { transform: scale(1.2); opacity: 1; }
            100% { transform: scale(0.95); opacity: 0.8; }
        }
        .badge {
            font-size: 11px;
            padding: 4px 10px;
            border-radius: 20px;
            font-weight: 600;
            background: rgba(56, 189, 248, 0.12);
            color: var(--primary);
            border: 1px solid rgba(56, 189, 248, 0.25);
        }
        .card {
            background: var(--card-bg);
            border: 1px solid var(--card-border);
            border-radius: 20px;
            padding: 18px;
            backdrop-filter: blur(16px);
        }
        .card-title {
            font-size: 13px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.8px;
            color: var(--text-muted);
            margin-bottom: 14px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        /* Voice Section */
        .voice-section {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 12px;
            padding: 10px 6px;
            text-align: center;
        }
        .voice-mic-btn {
            width: 66px;
            height: 66px;
            border-radius: 50%;
            background: linear-gradient(135deg, #0284c7, #6366f1);
            border: 2px solid rgba(255, 255, 255, 0.2);
            color: white;
            font-size: 26px;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            box-shadow: 0 4px 20px rgba(99, 102, 241, 0.35);
            transition: all 0.2s ease;
        }
        .voice-mic-btn:active { transform: scale(0.92); }
        .voice-mic-btn.listening {
            animation: pulse-mic 1.6s infinite;
            background: linear-gradient(135deg, #0284c7, #6366f1);
        }
        .voice-mic-btn.wake-active {
            animation: pulse-wake 0.7s infinite;
            background: linear-gradient(135deg, #059669, #34d399) !important;
        }
        @keyframes pulse-mic {
            0% { box-shadow: 0 0 0 0 rgba(99, 102, 241, 0.6); }
            70% { box-shadow: 0 0 0 16px rgba(99, 102, 241, 0); }
            100% { box-shadow: 0 0 0 0 rgba(99, 102, 241, 0); }
        }
        @keyframes pulse-wake {
            0% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.9); }
            70% { box-shadow: 0 0 0 22px rgba(52, 211, 153, 0); }
            100% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0); }
        }
        .voice-transcript {
            font-size: 14px;
            font-style: italic;
            color: var(--text-muted);
            min-height: 20px;
        }

        /* Dual Audio Visualizer: Waveform Oscilloscope & Spectrogram Waterfall */
        .vis-container { width: 100%; margin-top: 12px; display: flex; flex-direction: column; gap: 10px; }
        .vis-box { position: relative; width: 100%; background: #020617; border: 1px solid #1e293b; border-radius: 12px; overflow: hidden; box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.6); }
        .vis-header { display: flex; justify-content: space-between; align-items: center; padding: 6px 12px; background: rgba(15, 23, 42, 0.9); border-bottom: 1px solid #1e293b; font-size: 11px; font-weight: 700; letter-spacing: 0.5px; }
        .vis-header .live-indicator { display: inline-flex; align-items: center; gap: 6px; }
        .vis-header .live-indicator::before { content: ""; width: 7px; height: 7px; border-radius: 50%; animation: pulse-dot 1.2s infinite ease-in-out; }
        .live-wave .live-indicator { color: #38bdf8; }
        .live-wave .live-indicator::before { background: #38bdf8; box-shadow: 0 0 8px #38bdf8; }
        .live-spec .live-indicator { color: #c084fc; }
        .live-spec .live-indicator::before { background: #c084fc; box-shadow: 0 0 8px #c084fc; }
        @keyframes pulse-dot { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(0.85); } }
        .freq-tag { border-radius: 5px; padding: 2px 7px; font-size: 10px; font-family: 'Consolas', monospace; font-weight: 600; }
        .tag-wave { background: rgba(56, 189, 248, 0.12); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.3); }
        .tag-spec { background: rgba(192, 132, 252, 0.12); color: #c084fc; border: 1px solid rgba(192, 132, 252, 0.3); }

        #waveform { width: 100%; height: 70px; display: block; background: transparent; }
        #spectrogram { width: 100%; height: 110px; display: block; background: #020617; }

        .spectrogram-wrap { position: relative; width: 100%; height: 110px; }
        .spectrogram-axis { position: absolute; right: 8px; top: 0; bottom: 0; display: flex; flex-direction: column; justify-content: space-between; pointer-events: none; font-size: 9px; font-family: 'Consolas', monospace; font-weight: 600; color: #64748b; text-align: right; z-index: 2; padding: 4px 0; }
        .spectrogram-axis .axis-highlight { color: #38bdf8; font-weight: 700; text-shadow: 0 0 4px rgba(56, 189, 248, 0.5); }

        .cutoff-line-high { position: absolute; left: 0; right: 0; top: 57.5%; border-top: 1px dashed rgba(56, 189, 248, 0.4); pointer-events: none; z-index: 1; }
        .cutoff-line-low { position: absolute; left: 0; right: 0; top: 97.75%; border-top: 1px dashed rgba(56, 189, 248, 0.4); pointer-events: none; z-index: 1; }

        .spectrogram-legend { display: flex; align-items: center; justify-content: space-between; padding: 4px 12px; background: #0b1120; border-top: 1px solid #1e293b; font-size: 10px; color: #94a3b8; font-family: 'Consolas', monospace; }
        .legend-bar { width: 90px; height: 7px; border-radius: 4px; background: linear-gradient(90deg, #020617 0%, #4338ca 20%, #db2777 45%, #ea580c 70%, #facc15 88%, #ffffff 100%); border: 1px solid rgba(255,255,255,0.15); }

        /* VU Meter */
        .vu-container { display: flex; flex-direction: column; gap: 6px; margin-top: 10px; background: rgba(15, 23, 42, 0.7); padding: 10px 14px; border-radius: 12px; border: 1px solid #1e293b; }
        .vu-row { display: flex; justify-content: space-between; align-items: center; font-size: 12px; }
        .vu-bar-bg { width: 100%; height: 7px; background: rgba(255, 255, 255, 0.08); border-radius: 4px; overflow: hidden; margin-top: 2px; }
        .vu-bar-fill { height: 100%; width: 0%; background: linear-gradient(90deg, #34d399 0%, #fbbf24 70%, #f87171 100%); transition: width 0.08s ease; }

        /* Script Transcripts List */
        .script-list { max-height: 380px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding-right: 4px; }
        .script-item { background: #0f172a; padding: 12px 14px; border-radius: 12px; border-left: 4px solid #38bdf8; position: relative; }
        .script-item.cmd { border-left-color: #34d399; }
        .script-item.wake { border-left-color: #fbbf24; }
        .script-item.ignore { border-left-color: #64748b; opacity: 0.85; }
        .script-header { display: flex; justify-content: space-between; align-items: center; font-size: 11px; color: #64748b; margin-bottom: 4px; }
        .script-badge { font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 4px; text-transform: uppercase; }
        .badge-cmd { background: rgba(52, 211, 153, 0.15); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.3); }
        .badge-wake { background: rgba(251, 191, 36, 0.15); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.3); }
        .badge-ignore { background: rgba(100, 116, 139, 0.2); color: #94a3b8; border: 1px solid rgba(100, 116, 139, 0.3); }
        .script-text { font-size: 15px; font-weight: 700; color: #f8fafc; }
        .script-meta { font-size: 12px; color: #94a3b8; margin-top: 4px; }

        /* Power & Sliders */
        .power-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }
        .power-status { font-size: 19px; font-weight: 800; }
        .toggle-btn { background: rgba(255, 255, 255, 0.08); border: 1px solid var(--card-border); color: var(--text-main); padding: 10px 22px; border-radius: 24px; font-size: 14px; font-weight: 700; cursor: pointer; transition: all 0.2s ease; }
        .toggle-btn.active { background: #0284c7; border-color: var(--primary); box-shadow: 0 0 16px var(--primary-glow); }
        .control-group { margin-bottom: 16px; }
        .control-label { display: flex; justify-content: space-between; font-size: 13px; color: var(--text-muted); margin-bottom: 8px; font-weight: 600; }
        .val-badge { color: var(--text-main); font-weight: 700; }
        input[type="range"] { -webkit-appearance: none; width: 100%; height: 10px; border-radius: 5px; background: rgba(255, 255, 255, 0.1); outline: none; }
        input[type="range"]::-webkit-slider-thumb { -webkit-appearance: none; width: 22px; height: 22px; border-radius: 50%; background: #ffffff; cursor: pointer; box-shadow: 0 0 10px rgba(0,0,0,0.5); }
        #slider-cct { background: linear-gradient(to right, #ff9e43, #ffe6c7, #dbeaff, #85b8ff); }
        .presets-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 10px; }
        .preset-btn { background: rgba(255, 255, 255, 0.04); border: 1px solid var(--card-border); border-radius: 12px; padding: 10px 6px; color: var(--text-main); font-size: 12px; font-weight: 600; cursor: pointer; text-align: center; transition: all 0.15s ease; }
        .preset-btn.active { background: rgba(56, 189, 248, 0.15); border-color: var(--primary); color: var(--primary); }

        /* Sensors */
        .sensor-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
        .sensor-tile { background: rgba(255, 255, 255, 0.02); border: 1px solid var(--card-border); border-radius: 14px; padding: 12px; display: flex; flex-direction: column; gap: 4px; }
        .sensor-val { font-size: 20px; font-weight: 800; color: #ffffff; }
        .sensor-sub { font-size: 11px; color: var(--text-muted); }
        .posture-banner { margin-top: 10px; padding: 10px 14px; border-radius: 12px; font-size: 13px; font-weight: 700; display: flex; justify-content: space-between; align-items: center; background: rgba(52, 211, 153, 0.1); color: var(--success); border: 1px solid rgba(52, 211, 153, 0.25); }
        .posture-banner.danger { background: rgba(248, 113, 113, 0.15); color: var(--danger); border-color: rgba(248, 113, 113, 0.3); animation: blink 0.8s infinite; }
        @keyframes blink { 50% { opacity: 0.6; } }
        .study-progress-bar { width: 100%; height: 6px; background: rgba(255, 255, 255, 0.08); border-radius: 3px; margin-top: 8px; overflow: hidden; }
        .study-progress-fill { height: 100%; width: 0%; background: var(--primary); transition: width 0.3s ease; }
        .action-row { display: flex; gap: 8px; margin-top: 6px; }
        .action-btn { flex: 1; padding: 8px 10px; background: rgba(255, 255, 255, 0.05); border: 1px solid var(--card-border); border-radius: 10px; color: var(--text-main); font-size: 11px; font-weight: 600; cursor: pointer; }
        .action-btn:active { background: rgba(255, 255, 255, 0.1); }
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <div class="header">
            <h1><span class="live-dot"></span> SMART LAMP AI</h1>
            <div style="display:flex; align-items:center; gap:6px;">
                <span class="badge" id="net-badge">LAN IOT</span>
                <a href="/wifi" style="text-decoration:none; font-size:11px; padding:4px 9px; border-radius:20px; font-weight:700; background:rgba(255,255,255,0.08); color:#e2e8f0; border:1px solid rgba(255,255,255,0.14);">⚙️ Wi-Fi</a>
            </div>
        </div>

        <!-- LAN Access Banner (Điều khiển trên Wi-Fi nhà không cần bám SoftAP) -->
        <div class="card" id="lan-card" style="padding:12px 16px; border-color: rgba(52, 211, 153, 0.3);">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                <div style="font-size:12px;">
                    <div style="color:var(--text-muted); font-size:11px;">Wi-Fi nhà đang kết nối:</div>
                    <div style="font-weight:700; color:var(--success);" id="lan-ssid-txt">Đang kiểm tra...</div>
                </div>
                <div style="display:flex; gap:6px; align-items:center;">
                    <span id="lan-url-pill" style="font-family:monospace; font-size:11px; background:rgba(15,23,42,0.8); padding:5px 8px; border-radius:8px; color:var(--primary); border:1px solid var(--card-border);">http://smartlamp.local</span>
                    <button class="action-btn" style="flex:0 0 auto; padding:5px 9px;" onclick="copyLampUrl()">📋 Copy</button>
                </div>
            </div>
            <div style="font-size:10px; color:var(--text-muted); margin-top:6px;">
                💡 Chuyển điện thoại sang cùng Wi-Fi nhà và mở <strong>http://smartlamp.local</strong> (hoặc IP ở trên) để điều khiển đèn bất kỳ lúc nào.
            </div>
        </div>

        <!-- Light Controls (Đưa lên đầu để điều chỉnh ngay sau khi cài Wi-Fi) -->
        <div class="card" style="border-color: rgba(56, 189, 248, 0.35);">
            <div class="card-title">
                <span>Điều Khiển Chiếu Sáng</span>
                <span id="mode-badge" style="font-size: 11px; color: var(--primary);">Học Tập</span>
            </div>

            <div class="power-row">
                <div>
                    <div class="power-status" id="pwr-text">BẬT ĐÈN</div>
                    <div style="font-size: 12px; color: var(--text-muted);">Trạng thái nguồn • Đồng bộ 2 chiều</div>
                </div>
                <button class="toggle-btn active" id="pwr-btn" onclick="togglePower()">BẬT</button>
            </div>

            <div class="control-group">
                <div class="control-label">
                    <span>Độ Sáng (PWM Quang Học)</span>
                    <span class="val-badge" id="br-val">80%</span>
                </div>
                <input type="range" id="slider-br" min="1" max="100" value="80" oninput="onBrightnessChange(this.value)">
            </div>

            <div class="control-group">
                <div class="control-label">
                    <span>Nhiệt Màu CCT (2 Kênh LED)</span>
                    <span class="val-badge" id="cct-val">5000K</span>
                </div>
                <input type="range" id="slider-cct" min="2700" max="6500" step="100" value="5000" oninput="onCctChange(this.value)">
            </div>

            <div class="control-label" style="margin-top: 14px;">Chế Độ Chiếu Sáng Công Thái Học:</div>
            <div class="presets-grid">
                <button class="preset-btn active" onclick="setPreset(0)">🎓 Học Tập</button>
                <button class="preset-btn" onclick="setPreset(1)">📖 Đọc Sách</button>
                <button class="preset-btn" onclick="setPreset(2)">💻 Máy Tính</button>
                <button class="preset-btn" onclick="setPreset(3)">☕ Thư Giãn</button>
                <button class="preset-btn" onclick="setPreset(4)">🌙 Ban Đêm</button>
                <button class="preset-btn" onclick="setPreset(5)">🎛️ Thủ Công</button>
            </div>
        </div>

        <!-- Sensor Telemetry & Battery -->
        <div class="card">
            <div class="card-title">
                <span>Giám Sát Cảm Biến Thời Gian Thực</span>
                <span style="font-size: 10px; color: var(--success);">LIVE LAN</span>
            </div>

            <div class="sensor-grid">
                <div class="sensor-tile">
                    <span class="sensor-sub">Cự Ly Laser ToF</span>
                    <span class="sensor-val" id="dist-val">-- cm</span>
                    <span class="sensor-sub" id="dist-tag">Đang đo...</span>
                </div>
                <div class="sensor-tile">
                    <span class="sensor-sub">Thời Gian Học</span>
                    <span class="sensor-val" id="study-val">00:00</span>
                    <span class="sensor-sub" id="pir-status">Chưa có người</span>
                </div>
                <div class="sensor-tile">
                    <span class="sensor-sub">Nhiệt Độ / Độ Ẩm</span>
                    <span class="sensor-val" id="env-val">--°C</span>
                    <span class="sensor-sub" id="hum-val">Độ ẩm: --%</span>
                </div>
                <div class="sensor-tile">
                    <span class="sensor-sub">Cường Độ Sáng</span>
                    <span class="sensor-val" id="lux-val">-- Lux</span>
                    <span class="sensor-sub" id="press-val">-- hPa</span>
                </div>
                <div class="sensor-tile" style="grid-column: span 2;">
                    <span class="sensor-sub">Nguồn &amp; Pin (INA219)</span>
                    <div style="display:flex; justify-content:space-between; align-items:baseline;">
                        <span class="sensor-val" id="bat-val">--%</span>
                        <span class="sensor-sub" id="bat-sub">-- V • -- mA</span>
                    </div>
                </div>
            </div>

            <div class="study-progress-bar">
                <div class="study-progress-fill" id="study-progress"></div>
            </div>

            <div class="posture-banner" id="posture-banner">
                <span id="posture-txt">Tư thế: Đang phân tích...</span>
                <span id="posture-alert">[CHUẨN]</span>
            </div>
        </div>

        <!-- Hardware Speaker & Audio Test -->
        <div class="card">
            <div class="card-title">Kiểm Tra Ngoại Vi Mạch</div>
            <div class="action-row">
                <button class="action-btn" onclick="testSpeakerChime()">🔔 Phát Tiếng Bíp</button>
                <button class="action-btn" onclick="testSpeakerVoice()">🗣️ Lời Chào AI</button>
            </div>
        </div>

        <!-- Voice Assistant & Continuous Mic -->
        <div class="card" style="border-color: rgba(99, 102, 241, 0.35);">
            <div class="card-title">
                <span>Trợ Lý Giọng Nói (Wake Word 24/7)</span>
                <span id="voice-mode-badge" style="font-size: 10px; color: var(--success); font-weight: 700;">ĐANG LẮNG NGHE</span>
            </div>
            <div class="voice-section">
                <button class="voice-mic-btn listening" id="mic-btn" onclick="toggleVoiceContinuous()">🎙️</button>
                <div class="voice-transcript" id="voice-txt">Nói <strong>"Hey Shine"</strong> hoặc <strong>"Đèn ơi"</strong> để gọi...</div>
                <div style="font-size: 11px; color: var(--text-muted); margin-top: 2px;">
                    Thu âm liên tục • Kích hoạt ngay khi nhận từ khóa đánh thức
                </div>
            </div>
        </div>

        <!-- Chẩn Đoán Micro: Sóng Âm Thanh (Oscilloscope) & Phổ Đồ (Spectrogram FFT) -->
        <div class="card" style="border-color: rgba(56, 189, 248, 0.35);">
            <div class="card-title">
                <span>Chẩn Đoán Micro &amp; Bản Phổ Âm Thanh</span>
                <span style="font-size: 11px; color: var(--primary); font-weight: 700;">DUAL VISUALIZER</span>
            </div>

            <!-- VU Meter & Voice Activity Detection -->
            <div class="vu-container">
                <div class="vu-row">
                    <span id="mic-vad-status"><span style="color: #94a3b8;">👂 Tiếng ồn môi trường / Chờ nói...</span></span>
                    <span style="font-family: 'Consolas', monospace; font-size: 11px; color: var(--primary);" id="vis-mic-peak">0% (Peak: 0)</span>
                </div>
                <div class="vu-bar-bg">
                    <div class="vu-bar-fill" id="mic-vu-bar"></div>
                </div>
            </div>

            <!-- Dual Audio Visualizer: Waveform (Top) + Spectrogram FFT (Bottom) -->
            <div class="vis-container">
                <!-- Top: Oscilloscope Waveform (Time Domain) -->
                <div class="vis-box">
                    <div class="vis-header live-wave">
                        <span class="live-indicator">DẠNG SÓNG ÂM THANH (OSCILLOSCOPE)</span>
                        <span class="freq-tag tag-wave">Miền Thời Gian • 16kHz</span>
                    </div>
                    <canvas id="waveform" width="520" height="70"></canvas>
                </div>

                <!-- Bottom: Spectrogram Waterfall (Frequency Domain) -->
                <div class="vis-box">
                    <div class="vis-header live-spec">
                        <span class="live-indicator">PHỔ ĐỒ TẦN SỐ (SPECTROGRAM FFT)</span>
                        <span class="freq-tag tag-spec">Bandpass: 180Hz - 3400Hz</span>
                    </div>
                    <div class="spectrogram-wrap">
                        <canvas id="spectrogram" width="520" height="110"></canvas>
                        <div class="cutoff-line-high" title="Bandpass High Cutoff: 3400Hz"></div>
                        <div class="cutoff-line-low" title="Bandpass Low Cutoff: 180Hz"></div>
                        <div class="spectrogram-axis">
                            <span>8.0 kHz</span>
                            <span class="axis-highlight">3.4 kHz (Cutoff)</span>
                            <span>1.5 kHz (Formant)</span>
                            <span class="axis-highlight">180 Hz (Cutoff)</span>
                            <span>0 Hz</span>
                        </div>
                    </div>
                    <div class="spectrogram-legend">
                        <span>Mức Năng Lượng (Energy dB):</span>
                        <div style="display:flex; align-items:center; gap:8px;">
                            <span>-60 dB</span>
                            <div class="legend-bar"></div>
                            <span>0 dB</span>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Bản Script Lời Nói Phân Tích (Transcripts History) -->
        <div class="card">
            <div class="card-title">
                <span>Bản Script Lời Nói Phân Tích (Text Script)</span>
                <span style="font-size: 11px; color: var(--success); font-weight: 600; display: inline-flex; align-items: center; gap: 6px;">
                    <span style="width: 7px; height: 7px; border-radius: 50%; background: #10b981; box-shadow: 0 0 6px #10b981;"></span>
                    Tự Động Ghi Lệnh
                </span>
            </div>

            <!-- Quick Speech Command Cheat Sheet -->
            <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid #334155; border-radius: 12px; padding: 10px 12px; margin-bottom: 12px; font-size: 12px;">
                <div style="color: #38bdf8; font-weight: 700; margin-bottom: 5px;">📢 CÁCH RA LỆNH CHO ĐÈN THÔNG MINH:</div>
                <div style="display: flex; flex-direction: column; gap: 5px; color: #cbd5e1; line-height: 1.4;">
                    <div>
                        <strong style="color: #fbbf24;">1. Từ khóa đánh thức:</strong>
                        <span style="background: #1e293b; color: #fbbf24; padding: 2px 6px; border-radius: 4px; font-family: monospace; font-size: 11px;">"Hey Shine"</span>
                        <span style="background: #1e293b; color: #fbbf24; padding: 2px 6px; border-radius: 4px; font-family: monospace; font-size: 11px;">"Đèn ơi"</span>
                        <span style="background: #1e293b; color: #fbbf24; padding: 2px 6px; border-radius: 4px; font-family: monospace; font-size: 11px;">"Shine ơi"</span>
                    </div>
                    <div>
                        <strong style="color: #34d399;">2. Lệnh trực tiếp:</strong>
                        <span style="background: #1e293b; color: #34d399; padding: 2px 5px; border-radius: 4px; font-size: 11px;">"Bật đèn"</span>
                        <span style="background: #1e293b; color: #34d399; padding: 2px 5px; border-radius: 4px; font-size: 11px;">"Tắt đèn"</span>
                        <span style="background: #1e293b; color: #34d399; padding: 2px 5px; border-radius: 4px; font-size: 11px;">"Học bài"</span>
                        <span style="background: #1e293b; color: #34d399; padding: 2px 5px; border-radius: 4px; font-size: 11px;">"Đọc sách"</span>
                        <span style="background: #1e293b; color: #34d399; padding: 2px 5px; border-radius: 4px; font-size: 11px;">"Tăng sáng"</span>
                    </div>
                </div>
            </div>

            <!-- Transcripts List Container -->
            <div class="script-list" id="script-list">
                <div style="color: #94a3b8; text-align: center; padding: 36px 12px; line-height: 1.6;">
                    <div style="font-size: 26px; margin-bottom: 6px;">🎙️</div>
                    <strong>Micro đang tự động lắng nghe!</strong><br>
                    Hãy nói gần máy tính hoặc điện thoại: <em>"Đèn ơi"</em> hoặc <em>"Bật đèn"</em>, hệ thống sẽ tự động cập nhật ngay lập tức.
                </div>
            </div>
        </div>
    </div>

    <script>
        let g_state = { power: true, brightness: 80, cct: 5000, mode: 0 };
        let g_last_local_edit_ms = 0;
        let g_lan_ip = "";
        let g_presets = [
            { name: "Học Tập", cct: 5000, br: 80 },
            { name: "Đọc Sách", cct: 4000, br: 70 },
            { name: "Máy Tính", cct: 4000, br: 40 },
            { name: "Thư Giãn", cct: 3000, br: 35 },
            { name: "Ban Đêm", cct: 2700, br: 10 },
            { name: "Thủ Công", cct: 4000, br: 80 }
        ];

        function copyLampUrl() {
            const url = g_lan_ip ? `http://${g_lan_ip}` : "http://smartlamp.local";
            if (navigator.clipboard) {
                navigator.clipboard.writeText(url).then(() => alert("Đã sao chép: " + url));
            } else {
                prompt("Mở địa chỉ này trên Wi-Fi nhà:", url);
            }
        }

        let debounceTimer = null;
        function sendLampUpdate() {
            g_last_local_edit_ms = Date.now();
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => {
                fetch(`/api/lamp?pwr=${g_state.power ? 1 : 0}&br=${g_state.brightness}&cct=${g_state.cct}&mode=${g_state.mode}`)
                    .catch(e => console.error("Update err:", e));
            }, 60);
        }

        function togglePower() {
            g_state.power = !g_state.power;
            updatePowerUI();
            sendLampUpdate();
        }

        function updatePowerUI() {
            const btn = document.getElementById('pwr-btn');
            const txt = document.getElementById('pwr-text');
            if (g_state.power) {
                btn.classList.add('active');
                btn.innerText = 'BẬT';
                txt.innerText = 'BẬT ĐÈN';
                txt.style.color = '#38bdf8';
            } else {
                btn.classList.remove('active');
                btn.innerText = 'TẮT';
                txt.innerText = 'ĐÃ TẮT';
                txt.style.color = '#94a3b8';
            }
        }

        function onBrightnessChange(val) {
            g_state.brightness = parseInt(val);
            document.getElementById('br-val').innerText = `${g_state.brightness}%`;
            sendLampUpdate();
        }

        function onCctChange(val) {
            g_state.cct = parseInt(val);
            document.getElementById('cct-val').innerText = `${g_state.cct}K`;
            sendLampUpdate();
        }

        function setPreset(idx) {
            if (idx < 0 || idx >= g_presets.length) return;
            g_state.mode = idx;
            g_state.cct = g_presets[idx].cct;
            g_state.brightness = g_presets[idx].br;
            g_state.power = true;

            document.getElementById('slider-br').value = g_state.brightness;
            document.getElementById('slider-cct').value = g_state.cct;
            document.getElementById('br-val').innerText = `${g_state.brightness}%`;
            document.getElementById('cct-val').innerText = `${g_state.cct}K`;
            document.getElementById('mode-badge').innerText = g_presets[idx].name;

            document.querySelectorAll('.preset-btn').forEach((b, i) => {
                b.classList.toggle('active', i === idx);
            });

            updatePowerUI();
            sendLampUpdate();
        }

        function testSpeakerChime() {
            fetch('/api/speaker/chime').catch(e => console.error(e));
        }

        function testSpeakerVoice() {
            fetch('/api/speaker/voice').catch(e => console.error(e));
        }

        let g_esp_mic_peak = 0;

        // Live Fast Data Polling
        async function fetchSensorData() {
            try {
                const res = await fetch('/api/data');
                if (!res.ok) return;
                const d = await res.json();

                // 2-Way Sync Lamp Controls (reflect physical rotary knob & other LAN clients)
                if (Date.now() - g_last_local_edit_ms > 1200) {
                    g_state.power = !!d.power;
                    if (d.brightness > 0) {
                        g_state.brightness = d.brightness;
                        document.getElementById('slider-br').value = d.brightness;
                    }
                    g_state.cct = d.cct;
                    g_state.mode = d.mode;
                    document.getElementById('br-val').innerText = `${d.brightness}%`;
                    document.getElementById('slider-cct').value = d.cct;
                    document.getElementById('cct-val').innerText = `${d.cct}K`;
                    if (g_presets[d.mode]) {
                        document.getElementById('mode-badge').innerText = g_presets[d.mode].name;
                    }
                    document.querySelectorAll('.preset-btn').forEach((b, i) => {
                        b.classList.toggle('active', i === d.mode);
                    });
                    updatePowerUI();
                }

                // Network / LAN Access Info
                if (d.wifi_connected && d.wifi_ip) {
                    g_lan_ip = d.wifi_ip;
                    document.getElementById('net-badge').innerText = 'WIFI LAN';
                    document.getElementById('lan-ssid-txt').innerText = `✅ ${d.wifi_ssid || 'Wi-Fi Nhà'} (${d.wifi_ip})`;
                    document.getElementById('lan-url-pill').innerText = `http://${d.wifi_ip}`;
                } else {
                    g_lan_ip = "";
                    document.getElementById('net-badge').innerText = 'AP MODE';
                    document.getElementById('lan-ssid-txt').innerText = 'Chưa nối Wi-Fi nhà (Đang dùng SmartLamp-AI)';
                    document.getElementById('lan-url-pill').innerText = 'http://192.168.4.1';
                }

                // Battery / Power (INA219)
                if (d.bat_pct !== undefined) {
                    const srcTag = d.is_charging ? '⚡ Đang sạc' : (d.is_dc ? '🔌 Nguồn USB-C' : '🔋 Đang dùng pin');
                    document.getElementById('bat-val').innerText = `${d.bat_pct}%`;
                    document.getElementById('bat-sub').innerText = `${srcTag} • ${d.bat_v.toFixed(2)}V • ${d.bat_ma.toFixed(0)}mA`;
                }

                // Telemetry
                document.getElementById('dist-val').innerText = `${d.dist.toFixed(1)} cm`;
                document.getElementById('dist-tag').innerText = d.dist < 25 ? 'Quá gần (<25cm)' : (d.dist <= 65 ? 'Khoảng cách tốt' : 'Xa bàn học');
                document.getElementById('env-val').innerText = `${d.temp.toFixed(1)}°C`;
                document.getElementById('hum-val').innerText = `Độ ẩm: ${d.hum.toFixed(0)}%`;
                document.getElementById('lux-val').innerText = `${d.lux.toFixed(0)} Lux`;
                document.getElementById('press-val').innerText = `${d.press} hPa`;

                if (d.mic_peak !== undefined) {
                    g_esp_mic_peak = d.mic_peak;
                }

                // Posture analysis
                const postureBanner = document.getElementById('posture-banner');
                const postureTxt = document.getElementById('posture-txt');
                const postureAlert = document.getElementById('posture-alert');

                if (d.dist < 25.0) {
                    postureBanner.className = 'posture-banner danger';
                    postureTxt.innerText = 'Cảnh báo: Cúi quá sát (<25cm)!';
                    postureAlert.innerText = '[CÚI SÁT!]';
                } else if (d.dist <= 65.0) {
                    postureBanner.className = 'posture-banner';
                    postureTxt.innerText = 'Khoảng cách ngồi chuẩn công thái học';
                    postureAlert.innerText = '[CHUẨN]';
                } else if (d.dist <= 100.0) {
                    postureBanner.className = 'posture-banner';
                    postureBanner.style.color = '#fbbf24';
                    postureTxt.innerText = 'Ngồi hơi xa đèn';
                    postureAlert.innerText = '[NGỒI XA]';
                } else {
                    postureBanner.className = 'posture-banner';
                    postureBanner.style.color = '#94a3b8';
                    postureTxt.innerText = 'Không phát hiện người trước bàn';
                    postureAlert.innerText = '[RỜI BÀN]';
                }

                // Study Timer
                const m = Math.floor(d.session_sec / 60);
                const s = d.session_sec % 60;
                document.getElementById('study-val').innerText = `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
                document.getElementById('pir-status').innerText = d.presence ? 'Đang ngồi học' : 'Chưa có người';

                const progressPct = Math.min(100, (d.session_sec / (45 * 60)) * 100);
                const progressFill = document.getElementById('study-progress');
                progressFill.style.width = `${progressPct}%`;
                if (d.is_overdue) {
                    progressFill.style.background = 'var(--danger)';
                } else {
                    progressFill.style.background = 'var(--primary)';
                }

            } catch (e) {
                // Ignore transient network hiccups
            }
        }

        fetchSensorData();
        setInterval(fetchSensorData, 500);

        // =====================================================================
        // REAL-TIME AUDIO VISUALIZER: WAVEFORM OSCILLOSCOPE & SPECTROGRAM FFT
        // =====================================================================
        const waveCanvas = document.getElementById('waveform');
        const waveCtx = waveCanvas ? waveCanvas.getContext('2d') : null;

        const specCanvas = document.getElementById('spectrogram');
        const specCtx = specCanvas ? specCanvas.getContext('2d') : null;

        if (specCtx) {
            specCtx.fillStyle = '#020617';
            specCtx.fillRect(0, 0, specCanvas.width, specCanvas.height);
        }

        function getSpectrogramColor(val) {
            if (val < 0.03) return '#020617';
            if (val < 0.15) {
                const t = (val - 0.03) / 0.12;
                return `rgb(${Math.round(2 + t * 65)}, ${Math.round(6 + t * 50)}, ${Math.round(23 + t * 179)})`;
            }
            if (val < 0.35) {
                const t = (val - 0.15) / 0.20;
                return `rgb(${Math.round(67 + t * 152)}, ${Math.round(56 - t * 17)}, ${Math.round(202 - t * 83)})`;
            }
            if (val < 0.65) {
                const t = (val - 0.35) / 0.30;
                return `rgb(${Math.round(219 + t * 15)}, ${Math.round(39 + t * 49)}, ${Math.round(119 - t * 107)})`;
            }
            if (val < 0.85) {
                const t = (val - 0.65) / 0.20;
                return `rgb(${Math.round(234 + t * 16)}, ${Math.round(88 + t * 116)}, ${Math.round(12 + t * 9)})`;
            }
            const t = (val - 0.85) / 0.15;
            return `rgb(${Math.round(250 + t * 5)}, ${Math.round(204 + t * 51)}, ${Math.round(21 + t * 234)})`;
        }

        function pushSpectrogramFrame(bins) {
            if (!specCanvas || !specCtx) return;
            const w = specCanvas.width;
            const h = specCanvas.height;
            const stepX = 3;

            specCtx.drawImage(specCanvas, stepX, 0, w - stepX, h, 0, 0, w - stepX, h);

            const numBins = (bins && bins.length > 0) ? bins.length : 32;
            const binHeight = h / numBins;

            for (let i = 0; i < numBins; i++) {
                let val = (bins && bins.length > i) ? bins[i] : 0.0;
                if (val === 0.0) {
                    val = (i < 3) ? (0.012 + Math.sin(Date.now() * 0.002 + i) * 0.006) : 0.0;
                }
                const y = h - (i + 1) * binHeight;
                specCtx.fillStyle = getSpectrogramColor(val);
                specCtx.fillRect(w - stepX, y, stepX, Math.ceil(binHeight) + 1);
            }
        }

        function drawWaveformAnimation(samples, isVoice) {
            if (!waveCanvas || !waveCtx) return;
            const w = waveCanvas.width;
            const h = waveCanvas.height;

            waveCtx.fillStyle = '#020617';
            waveCtx.fillRect(0, 0, w, h);

            // Center grid line
            waveCtx.lineWidth = 1;
            waveCtx.strokeStyle = '#1e293b';
            waveCtx.beginPath();
            waveCtx.moveTo(0, h / 2);
            waveCtx.lineTo(w, h / 2);
            waveCtx.stroke();

            const count = (samples && samples.length > 0) ? samples.length : 64;

            waveCtx.shadowBlur = isVoice ? 12 : 7;
            waveCtx.shadowColor = '#38bdf8';
            waveCtx.lineWidth = 2.4;

            const grad = waveCtx.createLinearGradient(0, 0, w, 0);
            grad.addColorStop(0, '#38bdf8');
            grad.addColorStop(0.5, '#c084fc');
            grad.addColorStop(1, '#34d399');
            waveCtx.strokeStyle = grad;

            waveCtx.beginPath();
            const sliceWidth = w / (count - 1);
            let x = 0;

            for (let i = 0; i < count; i++) {
                let val = (samples && samples.length > i) ? samples[i] : 0.0;
                if (!samples || samples.length === 0) {
                    val = (Math.sin(i * 0.25 + Date.now() * 0.003) * 0.04);
                }
                const y = (h / 2) - (val * (h * 0.44));
                if (i === 0) waveCtx.moveTo(x, y);
                else waveCtx.lineTo(x, y);
                x += sliceWidth;
            }
            waveCtx.stroke();
            waveCtx.shadowBlur = 0;
        }

        // Web Audio API Stream Analyser
        let g_audioCtx = null;
        let g_analyser = null;
        let g_timeData = null;
        let g_freqData = null;

        async function initAudioEngine() {
            if (g_audioCtx && g_audioCtx.state === 'running') return;
            try {
                const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                g_audioCtx = new (window.AudioContext || window.webkitAudioContext)();
                g_analyser = g_audioCtx.createAnalyser();
                g_analyser.fftSize = 128;
                g_analyser.smoothingTimeConstant = 0.55;

                const src = g_audioCtx.createMediaStreamSource(stream);
                src.connect(g_analyser);

                g_timeData = new Uint8Array(g_analyser.fftSize);
                g_freqData = new Uint8Array(g_analyser.frequencyBinCount);
            } catch (err) {
                console.warn("[AUDIO ENGINE] Web Audio getUserMedia warning:", err);
            }
        }

        function runVisualizerFrame() {
            requestAnimationFrame(runVisualizerFrame);

            let samples = [];
            let bins = [];
            let peakPct = 0;
            let isVoice = false;

            if (g_analyser && g_timeData && g_freqData) {
                g_analyser.getByteTimeDomainData(g_timeData);
                g_analyser.getByteFrequencyData(g_freqData);

                let maxDiff = 0;
                for (let i = 0; i < 64; i++) {
                    let v = (g_timeData[i] - 128) / 128.0;
                    samples.push(v);
                    if (Math.abs(v) > maxDiff) maxDiff = Math.abs(v);
                }
                peakPct = Math.min(100, Math.round(maxDiff * 140));

                for (let i = 0; i < 32; i++) {
                    bins.push(g_freqData[i] / 255.0);
                }
            } else {
                // Smooth ambient shimmer combined with ESP32 mic peak telemetry
                const nowT = Date.now() * 0.003;
                const norm = Math.min(1.0, Math.max(0.04, g_esp_mic_peak / 1800.0));
                peakPct = Math.round(norm * 100);

                for (let i = 0; i < 64; i++) {
                    const s = norm * (0.6 * Math.sin(i * 0.35 + nowT * 4.0) + 0.3 * Math.sin(i * 0.8 + nowT * 8.0));
                    samples.push(s);
                }
                for (let i = 0; i < 32; i++) {
                    const b = norm * (i < 14 ? (0.85 - i * 0.04) : 0.12) * (0.6 + 0.4 * Math.sin(nowT * 3.0 + i));
                    bins.push(Math.min(1.0, Math.max(0.0, b)));
                }
            }

            isVoice = (peakPct >= 16) || (g_esp_mic_peak >= 380);

            drawWaveformAnimation(samples, isVoice);
            pushSpectrogramFrame(bins);

            // VU Meter UI Updates
            const vuBar = document.getElementById('mic-vu-bar');
            if (vuBar) vuBar.style.width = peakPct + '%';

            const peakEl = document.getElementById('vis-mic-peak');
            if (peakEl) {
                peakEl.innerText = `${peakPct}% (ESP Peak: ${g_esp_mic_peak})`;
                peakEl.style.color = isVoice ? '#38bdf8' : '#94a3b8';
            }

            const vadEl = document.getElementById('mic-vad-status');
            if (vadEl) {
                if (isVoice) {
                    vadEl.innerHTML = '<span style="color: #38bdf8; font-weight: 700; text-shadow: 0 0 8px rgba(56,189,248,0.7);">🎙️ ĐANG BẮT TIẾNG NÓI (VOICE ACTIVE)</span>';
                } else {
                    vadEl.innerHTML = '<span style="color: #94a3b8;">👂 Tiếng ồn môi trường / Chờ nói...</span>';
                }
            }
        }

        runVisualizerFrame();

        // =====================================================================
        // TRANSCRIPT HISTORY SCRIPT LIST & CONTINUOUS VOICE RECOGNITION
        // =====================================================================
        let g_transcripts = [];

        function addTranscript(text, type, badgeText, actionDesc) {
            const d = new Date();
            const timeStr = d.toLocaleTimeString('vi-VN', { hour12: false });
            const item = {
                id: Date.now(),
                time: timeStr,
                text: text,
                type: type, // 'cmd', 'wake', 'ignore'
                badge: badgeText,
                action: actionDesc
            };
            g_transcripts.unshift(item);
            if (g_transcripts.length > 25) g_transcripts.pop();
            renderTranscriptList();
        }

        function renderTranscriptList() {
            const list = document.getElementById('script-list');
            if (!list) return;
            if (g_transcripts.length === 0) {
                list.innerHTML = `
                    <div style="color: #94a3b8; text-align: center; padding: 36px 12px; line-height: 1.6;">
                        <div style="font-size: 26px; margin-bottom: 6px;">🎙️</div>
                        <strong>Micro đang tự động lắng nghe!</strong><br>
                        Hãy nói gần máy tính hoặc điện thoại: <em>"Đèn ơi"</em> hoặc <em>"Bật đèn"</em>, hệ thống sẽ tự động cập nhật ngay lập tức.
                    </div>
                `;
                return;
            }

            list.innerHTML = g_transcripts.map(it => `
                <div class="script-item ${it.type}">
                    <div class="script-header">
                        <span>${it.time}</span>
                        <span class="script-badge badge-${it.type}">${it.badge}</span>
                    </div>
                    <div class="script-text">"${it.text}"</div>
                    <div class="script-meta">${it.action}</div>
                </div>
            `).join('');
        }

        // Web Speech Recognition with Strict Wake Word Gating
        let recognition = null;
        let isListening = false;
        let continuousMode = true;
        let wakeWindowUntil = 0;

        const WAKE_WORDS = [
            "hey shine", "shine ơi", "đèn ơi", "ơi đèn", "ơi shine",
            "ê shine", "hây xai", "hê xai", "xai ơi", "xai", "shine",
            "hey siri", "trợ lý ơi", "alo đèn"
        ];

        function checkWakeWord(text) {
            for (let w of WAKE_WORDS) {
                let idx = text.indexOf(w);
                if (idx !== -1) {
                    let remainder = text.substring(idx + w.length).replace(/^[,\.\s\-\?\!]+/, "").trim();
                    return { hasWake: true, wakeWord: w, remainder: remainder };
                }
            }
            return { hasWake: false, wakeWord: null, remainder: text };
        }

        function initSpeech() {
            initAudioEngine();
            const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (!SpeechRec) {
                document.getElementById('voice-txt').innerText = "Trình duyệt không hỗ trợ Web Speech (Dùng Chrome/Safari/Edge)";
                return;
            }
            recognition = new SpeechRec();
            recognition.lang = 'vi-VN';
            recognition.continuous = true;
            recognition.interimResults = false;

            recognition.onstart = () => {
                isListening = true;
                document.getElementById('mic-btn').classList.add('listening');
                document.getElementById('voice-mode-badge').innerText = "ĐANG THU LIÊN TỤC";
                document.getElementById('voice-mode-badge').style.color = "var(--success)";
            };

            recognition.onend = () => {
                isListening = false;
                document.getElementById('mic-btn').classList.remove('listening');
                document.getElementById('mic-btn').classList.remove('wake-active');
                if (continuousMode) {
                    setTimeout(() => {
                        try { recognition.start(); } catch(e) {}
                    }, 250);
                } else {
                    document.getElementById('voice-mode-badge').innerText = "ĐÃ TẮT MIC";
                    document.getElementById('voice-mode-badge').style.color = "var(--text-muted)";
                    document.getElementById('voice-txt').innerText = "Bấm vào Micro để bật thu liên tục";
                }
            };

            recognition.onresult = (e) => {
                const now = Date.now();
                const lastIdx = e.results.length - 1;
                const text = e.results[lastIdx][0].transcript.toLowerCase().trim();
                const inWakeWindow = (now < wakeWindowUntil);
                const wakeInfo = checkWakeWord(text);

                if (wakeInfo.hasWake) {
                    if (!wakeInfo.remainder) {
                        // User said only "Hey Shine" / "Đèn ơi"
                        wakeWindowUntil = now + 6000;
                        document.getElementById('mic-btn').classList.add('wake-active');
                        document.getElementById('voice-txt').innerHTML = `🟢 <strong>Đã nhận "${wakeInfo.wakeWord}"!</strong> Đang đợi lệnh (6s)...`;
                        testSpeakerChime();
                        addTranscript(text, 'wake', `TỪ KHÓA: ${wakeInfo.wakeWord.toUpperCase()}`, '🟢 Kích hoạt phiên chờ lệnh trong 6 giây • Phát tiếng bíp xác nhận');
                    } else {
                        // User said "Hey Shine bật đèn..." in single shot
                        wakeWindowUntil = 0;
                        document.getElementById('mic-btn').classList.remove('wake-active');
                        document.getElementById('voice-txt').innerHTML = `🎯 <em>"${text}"</em>`;
                        const resDesc = executeVoiceCommand(wakeInfo.remainder);
                        addTranscript(text, 'cmd', 'ĐÃ NHẬN LỆNH', `⚡ ${resDesc}`);
                    }
                } else if (inWakeWindow) {
                    // Follow-up command within active wake window
                    wakeWindowUntil = 0;
                    document.getElementById('mic-btn').classList.remove('wake-active');
                    document.getElementById('voice-txt').innerHTML = `🎯 <em>"${text}"</em>`;
                    const resDesc = executeVoiceCommand(text);
                    addTranscript(text, 'cmd', 'ĐÃ NHẬN LỆNH (WAKE WINDOW)', `⚡ ${resDesc}`);
                } else {
                    // Casual speech without wake word -> Ignore & log clearly
                    document.getElementById('voice-txt').innerText = `💬 Bỏ qua: "${text}" (Cần gọi "Hey Shine" hoặc "Đèn ơi")`;
                    addTranscript(text, 'ignore', 'BỎ QUA - KHÔNG CÓ TỪ KHÓA', '💬 Cuộc trò chuyện tự nhiên ngoài phòng • Giữ nguyên trạng thái đèn');
                }
            };

            recognition.onerror = (e) => {
                if (e.error === 'no-speech') return;
                if (continuousMode) {
                    setTimeout(() => {
                        try { recognition.start(); } catch(err) {}
                    }, 400);
                }
            };
        }

        function toggleVoiceContinuous() {
            initAudioEngine();
            if (!recognition) initSpeech();
            if (!recognition) return;
            continuousMode = !continuousMode;
            if (continuousMode) {
                try { recognition.start(); } catch(e) {}
                document.getElementById('voice-txt').innerHTML = 'Nói <strong>"Hey Shine"</strong> hoặc <strong>"Đèn ơi"</strong> để gọi...';
            } else {
                try { recognition.stop(); } catch(e) {}
            }
        }

        function executeVoiceCommand(cmd) {
            let desc = "Đã thực hiện lệnh";
            if (cmd.includes("bật") || cmd.includes("mở")) {
                g_state.power = true;
                updatePowerUI();
                sendLampUpdate();
                testSpeakerChime();
                desc = "Bật đèn • Giữ nguyên mức sáng hiện tại";
            } else if (cmd.includes("tắt")) {
                g_state.power = false;
                updatePowerUI();
                sendLampUpdate();
                testSpeakerChime();
                desc = "Tắt đèn bàn";
            } else if (cmd.includes("đọc sách")) {
                setPreset(2);
                testSpeakerChime();
                desc = "Chế độ Đọc Sách • CCT: 3000K • Độ sáng: 70%";
            } else if (cmd.includes("học") || cmd.includes("học tập")) {
                setPreset(0);
                testSpeakerChime();
                desc = "Chế độ Học Tập • CCT: 5000K • Độ sáng: 80%";
            } else if (cmd.includes("làm việc")) {
                setPreset(1);
                testSpeakerChime();
                desc = "Chế độ Làm Việc • CCT: 4500K • Độ sáng: 90%";
            } else if (cmd.includes("thư giãn")) {
                setPreset(3);
                testSpeakerChime();
                desc = "Chế độ Thư Giãn • CCT: 2700K • Độ sáng: 50%";
            } else if (cmd.includes("ban đêm") || cmd.includes("ngủ")) {
                setPreset(4);
                testSpeakerChime();
                desc = "Chế độ Ban Đêm • CCT: 2700K • Độ sáng: 20%";
            } else if (cmd.includes("tập trung")) {
                setPreset(5);
                testSpeakerChime();
                desc = "Chế độ Tập Trung • CCT: 6000K • Độ sáng: 100%";
            } else if (cmd.includes("vàng") || cmd.includes("ấm")) {
                onCctChange(2700);
                document.getElementById('slider-cct').value = 2700;
                testSpeakerChime();
                desc = "Chỉnh nhiệt màu Vàng Ấm (2700K)";
            } else if (cmd.includes("trắng") || cmd.includes("lạnh")) {
                onCctChange(6000);
                document.getElementById('slider-cct').value = 6000;
                testSpeakerChime();
                desc = "Chỉnh nhiệt màu Trắng Lạnh (6000K)";
            } else if (cmd.includes("sáng hơn") || cmd.includes("tăng")) {
                onBrightnessChange(Math.min(100, g_state.brightness + 25));
                document.getElementById('slider-br').value = g_state.brightness;
                testSpeakerChime();
                desc = `Tăng độ sáng lên ${g_state.brightness}%`;
            } else if (cmd.includes("tối hơn") || cmd.includes("giảm")) {
                onBrightnessChange(Math.max(10, g_state.brightness - 25));
                document.getElementById('slider-br').value = g_state.brightness;
                testSpeakerChime();
                desc = `Giảm độ sáng xuống ${g_state.brightness}%`;
            } else {
                testSpeakerVoice();
                desc = `Đã nhận diện: "${cmd}" • Phát phản hồi âm thanh`;
            }
            return desc;
        }

        initSpeech();
    </script>
</body>
</html>
)rawhtml";

inline void handle_root() {
    s_server.send_P(200, "text/html; charset=utf-8", INDEX_HTML);
}

inline void handle_api_data() {
    float dist = sensors.getDistanceCm();
    float temp = sensors.getTemperature();
    float hum = sensors.getHumidity();
    float press = sensors.getPressure();
    float lux = sensors.getLux();
    bool motion = sensors.isMotionDetected();
    bool presence = sensors.isPresence();
    uint32_t sec = sensors.getSessionSeconds();
    bool overdue = sensors.isOverdue();
    int mic_peak = (int)g_mic_last_peak;

    bool wifi_ok = (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0));
    String ssid_safe = wifi_ok ? escape_json_str(WiFi.SSID()) : "";
    String ip_safe   = wifi_ok ? WiFi.localIP().toString() : "";

    char json_buf[768];
    snprintf(json_buf, sizeof(json_buf),
        "{\"power\":%s,\"brightness\":%d,\"cct\":%d,\"mode\":%d,"
        "\"dist\":%.1f,\"temp\":%.1f,\"hum\":%.1f,\"press\":%d,\"lux\":%.1f,"
        "\"motion\":%s,\"presence\":%s,\"session_sec\":%u,\"is_overdue\":%s,"
        "\"mic_peak\":%d,\"mic_online\":%s,"
        "\"bat_pct\":%d,\"bat_v\":%.2f,\"bat_ma\":%.1f,\"is_charging\":%s,\"is_dc\":%s,"
        "\"wifi_connected\":%s,\"wifi_ssid\":\"%s\",\"wifi_ip\":\"%s\"}",
        (lighting.getBrightness() > 0) ? "true" : "false",
        lighting.getBrightness(),
        lighting.getCct(),
        lighting.getMode(),
        dist, temp, hum, (int)press, lux,
        motion ? "true" : "false",
        presence ? "true" : "false",
        sec,
        overdue ? "true" : "false",
        mic_peak,
        g_mic_online ? "true" : "false",
        power.getBatteryPercent(),
        power.getVoltage(),
        power.getCurrentMa(),
        power.isCharging() ? "true" : "false",
        power.isDirectDc() ? "true" : "false",
        wifi_ok ? "true" : "false",
        ssid_safe.c_str(),
        ip_safe.c_str()
    );

    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", json_buf);
}

inline void handle_api_lamp() {
    int pwr = -1;
    int br = -1;
    int cct = -1;
    int mode = -1;

    if (s_server.hasArg("pwr")) pwr = s_server.arg("pwr").toInt();
    if (s_server.hasArg("br")) br = s_server.arg("br").toInt();
    if (s_server.hasArg("cct")) cct = s_server.arg("cct").toInt();
    if (s_server.hasArg("mode")) mode = s_server.arg("mode").toInt();

    lighting.setLampState(pwr, br, cct, mode, true);

    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", "{\"status\":\"OK\"}");
}

inline void handle_api_speaker_chime() {
    play_startup_chime();
    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", "{\"status\":\"CHIME_PLAYED\"}");
}

inline void handle_api_speaker_voice() {
    play_boot_voice();
    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", "{\"status\":\"VOICE_PLAYED\"}");
}

inline void init_embedded_web_server() {
    s_server.on("/", HTTP_GET, handle_root);
    s_server.on("/api/data", HTTP_GET, handle_api_data);
    s_server.on("/api/lamp", HTTP_GET, handle_api_lamp);
    s_server.on("/api/lamp", HTTP_POST, handle_api_lamp);
    s_server.on("/api/speaker/chime", HTTP_GET, handle_api_speaker_chime);
    s_server.on("/api/speaker/voice", HTTP_GET, handle_api_speaker_voice);

    register_captive_portal_routes(&s_server);

    s_server.begin();
    s_web_server_started = true;
    start_captive_portal_dns();
    Serial.println(F("[WEB SERVER] Embedded HTTP Server ONLINE on port 80!"));

    // Register mDNS domain: http://smartlamp.local
    if (MDNS.begin("smartlamp")) {
        MDNS.addService("http", "tcp", 80);
        Serial.println(F("[mDNS] Responding at http://smartlamp.local"));
    }
}

inline void handle_embedded_web_server_client() {
    if (s_web_server_started) {
        s_server.handleClient();
    }
}
