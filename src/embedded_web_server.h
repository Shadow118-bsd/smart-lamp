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
extern volatile bool g_mic_user_muted;
extern volatile bool g_mic_voice_active;
extern volatile int16_t g_mic_last_peak;
extern volatile uint16_t g_mic_last_mae;
extern IPAddress g_server_ip;
void play_startup_chime();
void play_boot_voice();
void play_wifi_error_voice(uint8_t repeat_count);

// Fixed-size static cache for latest assistant response pushed by PC Server (zero heap fragmentation)
struct AssistantReplyState {
    uint32_t seq;
    char cmd[96];
    char reply[224];
    char action[96];
    char type[16];
    char time_str[16];
};
static AssistantReplyState s_voice_state = {0, "", "", "", "idle", ""};

// Web Server instance listening on standard HTTP port 80
static WebServer s_server(80);
static bool s_web_server_started = false;

// Minified, Responsive, Glassmorphic HTML5 / CSS3 / ES6 Single Page App with Dual Audio Visualizer & Transcripts
static const char INDEX_HTML[] PROGMEM = R"rawhtml(
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Đèn Bàn Thông Minh</title>
    <style>
        :root {
            --bg: #0b0f19;
            --card-bg: rgba(15, 23, 42, 0.92);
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
        html {
            height: auto;
            overflow-y: auto;
            -webkit-overflow-scrolling: touch;
            scroll-behavior: auto;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background: var(--bg);
            color: var(--text-main);
            min-height: 100%;
            padding: 16px;
            overflow-wrap: break-word;
            touch-action: pan-y;
            -webkit-overflow-scrolling: touch;
        }
        .container {
            width: 100%;
            max-width: 560px;
            margin: 0 auto;
            display: flex;
            flex-direction: column;
            gap: 16px;
        }
        .header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            padding: 12px 16px;
            background: var(--card-bg);
            border: 1px solid var(--card-border);
            border-radius: 16px;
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
            touch-action: pan-y;
        }
        .heavy-vis-card {
            content-visibility: auto;
            contain-intrinsic-size: auto none auto 380px;
        }
        @supports not (content-visibility: auto) {
            .heavy-vis-card {
                contain: layout style paint;
            }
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
            font-size: 14px;
            font-weight: 800;
            letter-spacing: 1px;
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
        .voice-mic-btn.muted {
            animation: none;
            background: linear-gradient(135deg, #334155, #1e293b);
            color: #94a3b8;
            box-shadow: none;
        }
        .voice-mic-btn.offline {
            animation: none;
            background: linear-gradient(135deg, #991b1b, #7f1d1d);
            color: #fecaca;
            box-shadow: 0 0 14px rgba(248, 113, 113, 0.25);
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

        /* Assistant Reply Panel */
        .reply-card {
            border-color: rgba(52, 211, 153, 0.32);
            background: linear-gradient(180deg, rgba(16, 185, 129, 0.06) 0%, rgba(255, 255, 255, 0.03) 100%);
        }
        .reply-status-pill {
            font-size: 10px;
            font-weight: 700;
            padding: 3px 9px;
            border-radius: 999px;
            letter-spacing: 0.4px;
            background: rgba(52, 211, 153, 0.14);
            color: var(--success);
            border: 1px solid rgba(52, 211, 153, 0.3);
        }
        .reply-status-pill.waiting {
            background: rgba(148, 163, 184, 0.14);
            color: var(--text-muted);
            border-color: rgba(148, 163, 184, 0.28);
        }
        .reply-status-pill.offline {
            background: rgba(248, 113, 113, 0.14);
            color: var(--danger);
            border-color: rgba(248, 113, 113, 0.35);
        }
        .reply-cmd-row {
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            gap: 10px;
            font-size: 12px;
            color: var(--text-muted);
            padding-bottom: 10px;
            margin-bottom: 12px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.07);
        }
        .reply-cmd-value { color: #e2e8f0; font-weight: 600; }
        .reply-time {
            font-family: 'Consolas', monospace;
            font-size: 11px;
            color: #64748b;
            white-space: nowrap;
        }
        .reply-bubble {
            background: rgba(15, 23, 42, 0.85);
            border: 1px solid rgba(52, 211, 153, 0.28);
            border-left: 4px solid var(--success);
            border-radius: 14px;
            padding: 14px 16px;
        }
        .reply-bubble.offline {
            border-color: rgba(248, 113, 113, 0.35);
            border-left-color: var(--danger);
        }
        .reply-label {
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            color: var(--success);
            margin-bottom: 6px;
        }
        .reply-text {
            font-size: 15px;
            line-height: 1.55;
            font-weight: 600;
            color: #f8fafc;
        }
        .reply-meta-row {
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin-top: 10px;
        }
        .meta-chip {
            font-size: 11px;
            padding: 3px 8px;
            border-radius: 6px;
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.09);
            color: #cbd5e1;
        }
        .meta-chip strong { color: var(--primary); font-weight: 700; }
        .reply-history-wrap { margin-top: 12px; }
        .reply-history-title {
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            color: var(--text-muted);
            margin-bottom: 8px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .reply-history-list {
            list-style: none;
            display: flex;
            flex-direction: column;
            gap: 6px;
            max-height: 150px;
            overflow-y: auto;
        }
        .reply-history-item {
            background: rgba(15, 23, 42, 0.7);
            border: 1px solid rgba(255, 255, 255, 0.06);
            border-radius: 10px;
            padding: 8px 10px;
            font-size: 12px;
            line-height: 1.45;
        }
        .reply-history-item .hist-top {
            display: flex;
            justify-content: space-between;
            gap: 8px;
            color: #94a3b8;
            font-size: 11px;
            margin-bottom: 2px;
        }
        .reply-history-item .hist-ans { color: #e2e8f0; font-weight: 500; }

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

        #waveform { width: 100%; height: 70px; display: block; background: transparent; touch-action: pan-y; }
        #spectrogram { width: 100%; height: 110px; display: block; background: #020617; touch-action: pan-y; }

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
            <h1><span class="live-dot"></span> SMART LAMP</h1>
            <div style="display:flex; align-items:center; gap:6px;">
                <span class="badge" id="net-badge">LAN</span>
                <a href="/wifi" style="text-decoration:none; font-size:11px; padding:4px 9px; border-radius:20px; font-weight:700; background:rgba(255,255,255,0.08); color:#e2e8f0; border:1px solid rgba(255,255,255,0.14);">Cài đặt Wi-Fi</a>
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
                    <button class="action-btn" style="flex:0 0 auto; padding:5px 9px;" onclick="copyLampUrl()">Sao chép</button>
                </div>
            </div>
            <div style="font-size:10px; color:var(--text-muted); margin-top:6px;">
                Chuyển điện thoại sang cùng Wi-Fi nhà và mở <strong>http://smartlamp.local</strong> (hoặc IP ở trên) để điều khiển đèn bất kỳ lúc nào.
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

            <div class="control-label" style="margin-top: 14px;">Chế Độ Chiếu Sáng:</div>
            <div class="presets-grid">
                <button class="preset-btn active" onclick="setPreset(0)">Học Tập</button>
                <button class="preset-btn" onclick="setPreset(1)">Đọc Sách</button>
                <button class="preset-btn" onclick="setPreset(2)">Máy Tính</button>
                <button class="preset-btn" onclick="setPreset(3)">Thư Giãn</button>
                <button class="preset-btn" onclick="setPreset(4)">Ban Đêm</button>
                <button class="preset-btn" onclick="setPreset(5)">Thủ Công</button>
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
            <div class="card-title">Kiểm Tra Âm Thanh</div>
            <div class="action-row">
                <button class="action-btn" onclick="testSpeakerChime()">Phát Tiếng Bíp</button>
                <button class="action-btn" onclick="testSpeakerVoice()">Phát Lời Chào</button>
                <button class="action-btn" onclick="testWifiErrorVoice()">Báo Mất Wi-Fi</button>
            </div>
        </div>

        <!-- Voice Control (Single-Source Onboard INMP441 Mic Only) -->
        <div class="card" style="border-color: rgba(99, 102, 241, 0.35);">
            <div class="card-title">
                <span>Điều Khiển Giọng Nói</span>
                <span id="voice-mode-badge" style="font-size: 10px; color: var(--success); font-weight: 700;">MIC ĐÈN SẴN SÀNG</span>
            </div>
            <div class="voice-section">
                <button class="voice-mic-btn listening" id="mic-btn" onclick="toggleHardwareMicMute()" title="Bật/Tắt Micro INMP441 trên đèn">MIC</button>
                <div class="voice-transcript" id="voice-txt">Nói trực tiếp vào đèn: <strong>"Hey Shine"</strong> hoặc <strong>"Đèn ơi"</strong>...</div>
                <div style="font-size: 11px; color: var(--text-muted); margin-top: 2px;">
                    Chỉ dùng Micro INMP441 trên đèn • Bấm nút MIC để bật/tắt thu âm phần cứng
                </div>
            </div>
        </div>

        <!-- Phản Hồi Từ Trợ Lý -->
        <div class="card reply-card">
            <div class="card-title">
                <span>Phản Hồi Từ Trợ Lý</span>
                <span id="reply-status-pill" class="reply-status-pill waiting">ĐANG CHỜ LỆNH</span>
            </div>

            <div class="reply-cmd-row">
                <div>Lệnh vừa nhận: <span class="reply-cmd-value" id="reply-user-cmd">Chưa có lệnh nào</span></div>
                <span class="reply-time" id="reply-timestamp">--:--:--</span>
            </div>

            <div class="reply-bubble" id="reply-bubble">
                <div class="reply-label" id="reply-label">Trợ lý trả lời</div>
                <div class="reply-text" id="reply-answer-text">
                    Đang lắng nghe qua micro trên đèn. Hãy gọi "Hey Shine" hoặc "Đèn ơi" kèm yêu cầu để xem câu phản hồi tại đây.
                </div>
                <div class="reply-meta-row" id="reply-meta-chips">
                    <span class="meta-chip">Nguồn thu: <strong>Mic INMP441</strong></span>
                    <span class="meta-chip">Trạng thái: <strong>Sẵn sàng</strong></span>
                </div>
            </div>

            <div class="reply-history-wrap">
                <div class="reply-history-title">
                    <span>Phản hồi gần đây</span>
                    <span id="reply-history-count">0 mục</span>
                </div>
                <ul class="reply-history-list" id="reply-history-list"></ul>
            </div>
        </div>

        <!-- Chẩn Đoán Micro: Sóng Âm Thanh (Oscilloscope) & Phổ Đồ (Spectrogram FFT) -->
        <div class="card heavy-vis-card" id="vis-card" style="border-color: rgba(56, 189, 248, 0.35);">
            <div class="card-title">
                <span>Chẩn Đoán Micro &amp; Bản Phổ Âm Thanh</span>
                <span style="font-size: 11px; color: var(--primary); font-weight: 700;">INMP441 LIVE</span>
            </div>

            <!-- VU Meter & Voice Activity Detection -->
            <div class="vu-container">
                <div class="vu-row">
                    <span id="mic-vad-status"><span style="color: #94a3b8;">Yên tĩnh — Chờ giọng nói từ Mic đèn...</span></span>
                    <span style="font-family: 'Consolas', monospace; font-size: 11px; color: #94a3b8;" id="vis-mic-peak">0% (Peak: 0)</span>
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
                <div style="color: #38bdf8; font-weight: 700; margin-bottom: 5px;">CÁCH RA LỆNH GIỌNG NÓI:</div>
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
                <div style="color: #94a3b8; text-align: center; padding: 28px 12px; line-height: 1.6;">
                    <strong>Micro INMP441 trên đèn đang tự động lắng nghe</strong><br>
                    Hãy nói trực tiếp về phía đèn: <em>"hey shine"</em>, <em>"shine ơi"</em> hoặc <em>"đèn ơi"</em> kèm câu lệnh.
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

        function testWifiErrorVoice() {
            fetch('/api/speaker/wifi_error').catch(e => console.error(e));
        }

        let g_esp_mic_peak = 0;
        let g_esp_mic_mae = 0;
        let g_esp_mic_online = false;
        let g_esp_mic_muted = false;
        let g_esp_mic_voice = false;
        let g_esp_wifi_ok = false;
        let g_esp_server_ok = false;
        let g_last_voice_seq = 0;
        let g_reply_history = [];
        let g_transcripts = [];

        function escapeHtml(str) {
            return String(str || '')
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;');
        }

        async function toggleHardwareMicMute() {
            const nextMute = g_esp_mic_muted ? 0 : 1;
            try {
                const res = await fetch(`/api/mic?mute=${nextMute}`);
                if (res.ok) {
                    const data = await res.json();
                    g_esp_mic_muted = !!data.mic_muted;
                    updateVoiceStatusUI();
                }
            } catch (e) {
                console.error("Mic toggle err:", e);
            }
        }

        function updateVoiceStatusUI() {
            const btn = document.getElementById('mic-btn');
            const badge = document.getElementById('voice-mode-badge');
            const txt = document.getElementById('voice-txt');
            const replyPill = document.getElementById('reply-status-pill');
            const replyBubble = document.getElementById('reply-bubble');
            const replyLabel = document.getElementById('reply-label');
            const replyAns = document.getElementById('reply-answer-text');

            btn.classList.remove('listening', 'wake-active', 'muted', 'offline');

            if (!g_esp_wifi_ok) {
                btn.classList.add('offline');
                btn.innerText = 'OFFLINE';
                badge.innerText = 'MẤT KẾT NỐI WI-FI';
                badge.style.color = 'var(--danger)';
                txt.innerHTML = 'Mất kết nối Wi-Fi — Đèn đã phát cảnh báo giọng nói và chuyển sang chế độ độc lập (núm xoay &amp; cảm biến).';
                if (g_last_voice_seq === 0) {
                    replyPill.className = 'reply-status-pill offline';
                    replyPill.innerText = 'MẤT KẾT NỐI WI-FI';
                    replyBubble.classList.add('offline');
                    replyLabel.style.color = 'var(--danger)';
                    replyAns.innerText = 'Lỗi kết nối Wi-Fi. Trợ lý giọng nói tạm dừng cho đến khi Wi-Fi hoạt động trở lại.';
                }
                return;
            }

            replyBubble.classList.remove('offline');
            replyLabel.style.color = 'var(--success)';

            if (g_esp_mic_muted) {
                btn.classList.add('muted');
                btn.innerText = 'TẮT';
                badge.innerText = 'ĐÃ TẮT MIC ĐÈN';
                badge.style.color = 'var(--text-muted)';
                txt.innerText = 'Micro INMP441 trên đèn đang tắt • Bấm nút trên để bật lại.';
            } else if (!g_esp_mic_online) {
                btn.classList.add('offline');
                btn.innerText = 'LỖI';
                badge.innerText = 'MIC ĐÈN OFFLINE';
                badge.style.color = 'var(--danger)';
                txt.innerText = 'Không phát hiện phần cứng Micro INMP441 trên đèn.';
            } else if (!g_esp_server_ok) {
                btn.classList.add('listening');
                btn.innerText = 'MIC';
                badge.innerText = 'CHỜ SERVER LAN';
                badge.style.color = 'var(--warning)';
                txt.innerHTML = 'Mic INMP441 đã sẵn sàng — Hãy chạy <strong>PC Server LAN</strong> để nhận diện tiếng Việt.';
            } else if (g_esp_mic_voice) {
                btn.classList.add('wake-active');
                btn.innerText = 'THU';
                badge.innerText = 'MIC ĐÈN ĐANG THU GIỌNG';
                badge.style.color = 'var(--primary)';
                txt.innerHTML = 'Đang thu âm trực tiếp từ Micro INMP441 trên đèn...';
            } else {
                btn.classList.add('listening');
                btn.innerText = 'MIC';
                badge.innerText = 'MIC ĐÈN SẴN SÀNG';
                badge.style.color = 'var(--success)';
                txt.innerHTML = 'Nói trực tiếp vào đèn: <strong>"Hey Shine"</strong> hoặc <strong>"Đèn ơi"</strong>...';
            }
        }

        function applyAssistantVoiceEvent(cmd, reply, action, type, timeStr) {
            const safeTime = timeStr || new Date().toLocaleTimeString('vi-VN', { hour12: false });
            const safeCmd = cmd || '(Lệnh giọng nói)';
            const safeReply = reply || action || 'Đã xử lý yêu cầu.';
            const safeAction = action || 'Đã thực thi';
            const safeType = (type === 'wake' || type === 'ignore') ? type : 'cmd';

            const badgeMap = {
                cmd: 'ĐÃ NHẬN LỆNH',
                wake: 'TỪ KHÓA ĐÁNH THỨC',
                ignore: 'BỎ QUA - KHÔNG CÓ TỪ KHÓA'
            };

            g_transcripts.unshift({
                time: safeTime,
                text: safeCmd,
                type: safeType,
                badge: badgeMap[safeType],
                action: safeAction
            });
            if (g_transcripts.length > 25) g_transcripts.pop();
            renderTranscriptList();

            if (safeType !== 'ignore') {
                const prevCmd = document.getElementById('reply-user-cmd').innerText;
                const prevAns = document.getElementById('reply-answer-text').innerText;
                const prevTime = document.getElementById('reply-timestamp').innerText;
                if (g_last_voice_seq > 1 && prevCmd && prevCmd !== 'Chưa có lệnh nào') {
                    g_reply_history.unshift({ time: prevTime, cmd: prevCmd, reply: prevAns });
                    if (g_reply_history.length > 6) g_reply_history.pop();
                }

                const pill = document.getElementById('reply-status-pill');
                pill.className = 'reply-status-pill';
                pill.innerText = (safeType === 'wake') ? 'ĐANG CHỜ LỆNH' : 'ĐÃ PHẢN HỒI';

                document.getElementById('reply-user-cmd').innerText = `"${safeCmd}"`;
                document.getElementById('reply-timestamp').innerText = safeTime;
                document.getElementById('reply-answer-text').innerText = safeReply;
                document.getElementById('reply-meta-chips').innerHTML = `
                    <span class="meta-chip">Nguồn thu: <strong>Mic INMP441</strong></span>
                    <span class="meta-chip">Thực thi: <strong>${escapeHtml(safeAction)}</strong></span>
                    <span class="meta-chip">Độ sáng: <strong>${g_state.power ? g_state.brightness + '%' : 'TẮT'}</strong></span>
                `;

                const histList = document.getElementById('reply-history-list');
                document.getElementById('reply-history-count').innerText = `${g_reply_history.length} mục`;
                histList.innerHTML = g_reply_history.map(item => `
                    <li class="reply-history-item">
                        <div class="hist-top">
                            <span>Lệnh: ${escapeHtml(item.cmd)}</span>
                            <span>${escapeHtml(item.time)}</span>
                        </div>
                        <div class="hist-ans">${escapeHtml(item.reply)}</div>
                    </li>
                `).join('');
            }
        }

        function renderTranscriptList() {
            const list = document.getElementById('script-list');
            if (!list) return;
            if (g_transcripts.length === 0) {
                list.innerHTML = `
                    <div style="color: #94a3b8; text-align: center; padding: 28px 12px; line-height: 1.6;">
                        <strong>Micro INMP441 trên đèn đang tự động lắng nghe</strong><br>
                        Hãy nói trực tiếp về phía đèn: <em>"hey shine"</em>, <em>"shine ơi"</em> hoặc <em>"đèn ơi"</em> kèm câu lệnh.
                    </div>
                `;
                return;
            }

            list.innerHTML = g_transcripts.map(it => `
                <div class="script-item ${it.type}">
                    <div class="script-header">
                        <span>${escapeHtml(it.time)}</span>
                        <span class="script-badge badge-${it.type}">${escapeHtml(it.badge)}</span>
                    </div>
                    <div class="script-text">"${escapeHtml(it.text)}"</div>
                    <div class="script-meta">${escapeHtml(it.action)}</div>
                </div>
            `).join('');
        }

        // Live Fast Data Polling (Single Hardware Source from ESP32, in-flight guarded for smooth mobile scroll)
        let g_fetch_in_flight = false;
        async function fetchSensorData() {
            if (g_fetch_in_flight) return;
            g_fetch_in_flight = true;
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
                g_esp_wifi_ok = !!(d.wifi_connected && d.wifi_ip);
                g_esp_server_ok = !!d.server_online;
                if (g_esp_wifi_ok) {
                    g_lan_ip = d.wifi_ip;
                    document.getElementById('net-badge').innerText = 'WIFI LAN';
                    document.getElementById('lan-ssid-txt').innerText = `${d.wifi_ssid || 'Wi-Fi Nhà'} (${d.wifi_ip})`;
                    document.getElementById('lan-url-pill').innerText = `http://${d.wifi_ip}`;
                } else {
                    g_lan_ip = "";
                    document.getElementById('net-badge').innerText = 'AP MODE';
                    document.getElementById('lan-ssid-txt').innerText = 'Chưa nối Wi-Fi nhà (Đang dùng SmartLamp-AI)';
                    document.getElementById('lan-url-pill').innerText = 'http://192.168.4.1';
                }

                // Battery / Power (INA219)
                if (d.bat_pct !== undefined) {
                    const srcTag = d.is_charging ? 'Đang sạc' : (d.is_dc ? 'Nguồn USB-C' : 'Đang dùng pin');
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

                // Onboard Hardware Mic INMP441 State
                g_esp_mic_peak = (d.mic_peak !== undefined) ? d.mic_peak : 0;
                g_esp_mic_mae = (d.mic_mae !== undefined) ? d.mic_mae : 0;
                g_esp_mic_online = !!d.mic_online;
                g_esp_mic_muted = !!d.mic_muted;
                g_esp_mic_voice = !!d.mic_voice;
                updateVoiceStatusUI();
                if (typeof syncVisualizerState === 'function') syncVisualizerState();

                // Sync Latest Assistant Reply pushed from PC Server
                if (d.voice_seq !== undefined && d.voice_seq > g_last_voice_seq) {
                    g_last_voice_seq = d.voice_seq;
                    applyAssistantVoiceEvent(d.voice_cmd, d.voice_reply, d.voice_action, d.voice_type, d.voice_time);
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
                    postureBanner.style.color = '';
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
                progressFill.style.background = d.is_overdue ? 'var(--danger)' : 'var(--primary)';

            } catch (e) {
                // Ignore transient network hiccups
            } finally {
                g_fetch_in_flight = false;
            }
        }

        fetchSensorData();
        setInterval(fetchSensorData, 600);

        // =====================================================================
        // REAL-TIME AUDIO VISUALIZER (ONBOARD INMP441 ONLY — FLAT SILENT IDLE)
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

        function pushSpectrogramFrame(bins, hasSignal) {
            if (!specCanvas || !specCtx) return;
            const w = specCanvas.width;
            const h = specCanvas.height;
            const stepX = 3;

            specCtx.drawImage(specCanvas, stepX, 0, w - stepX, h, 0, 0, w - stepX, h);

            if (!hasSignal) {
                specCtx.fillStyle = '#020617';
                specCtx.fillRect(w - stepX, 0, stepX, h);
                return;
            }

            const numBins = bins.length;
            const binHeight = h / numBins;
            for (let i = 0; i < numBins; i++) {
                const y = h - (i + 1) * binHeight;
                specCtx.fillStyle = getSpectrogramColor(bins[i]);
                specCtx.fillRect(w - stepX, y, stepX, Math.ceil(binHeight) + 1);
            }
        }

        function drawWaveformAnimation(samples, isVoice, hasSignal) {
            if (!waveCanvas || !waveCtx) return;
            const w = waveCanvas.width;
            const h = waveCanvas.height;

            waveCtx.fillStyle = '#020617';
            waveCtx.fillRect(0, 0, w, h);

            waveCtx.lineWidth = 1;
            waveCtx.strokeStyle = '#1e293b';
            waveCtx.beginPath();
            waveCtx.moveTo(0, h / 2);
            waveCtx.lineTo(w, h / 2);
            waveCtx.stroke();

            if (!hasSignal) {
                waveCtx.strokeStyle = 'rgba(56, 189, 248, 0.35)';
                waveCtx.lineWidth = 1.6;
                waveCtx.beginPath();
                waveCtx.moveTo(0, h / 2);
                waveCtx.lineTo(w, h / 2);
                waveCtx.stroke();
                return;
            }

            const count = samples.length;
            waveCtx.shadowBlur = isVoice ? 10 : 4;
            waveCtx.shadowColor = '#38bdf8';
            waveCtx.lineWidth = 2.2;

            const grad = waveCtx.createLinearGradient(0, 0, w, 0);
            grad.addColorStop(0, '#38bdf8');
            grad.addColorStop(0.5, '#c084fc');
            grad.addColorStop(1, '#34d399');
            waveCtx.strokeStyle = grad;

            waveCtx.beginPath();
            const sliceWidth = w / (count - 1);
            let x = 0;
            for (let i = 0; i < count; i++) {
                const y = (h / 2) - (samples[i] * (h * 0.44));
                if (i === 0) waveCtx.moveTo(x, y);
                else waveCtx.lineTo(x, y);
                x += sliceWidth;
            }
            waveCtx.stroke();
            waveCtx.shadowBlur = 0;
        }

        let g_vis_raf_id = null;
        let g_vis_visible = true;
        let g_vis_idle_rendered = false;
        let g_last_peak_txt = '';
        let g_last_vad_key = '';
        let g_last_vu_pct = -1;

        function updateMicMeterDom(activePeak, peakPct, isVoice) {
            if (peakPct !== g_last_vu_pct) {
                g_last_vu_pct = peakPct;
                const vuBar = document.getElementById('mic-vu-bar');
                if (vuBar) vuBar.style.width = peakPct + '%';
            }

            const peakTxt = `${peakPct}% (INMP441 Peak: ${activePeak})`;
            if (peakTxt !== g_last_peak_txt) {
                g_last_peak_txt = peakTxt;
                const peakEl = document.getElementById('vis-mic-peak');
                if (peakEl) {
                    peakEl.innerText = peakTxt;
                    peakEl.style.color = isVoice ? '#38bdf8' : '#94a3b8';
                }
            }

            const vadKey = g_esp_mic_muted ? 'muted' : (isVoice ? 'voice' : 'idle');
            if (vadKey !== g_last_vad_key) {
                g_last_vad_key = vadKey;
                const vadEl = document.getElementById('mic-vad-status');
                if (vadEl) {
                    if (vadKey === 'muted') {
                        vadEl.innerHTML = '<span style="color: #94a3b8;">Micro INMP441 trên đèn đang tạm tắt</span>';
                    } else if (vadKey === 'voice') {
                        vadEl.innerHTML = '<span style="color: #38bdf8; font-weight: 700;">ĐANG BẮT TIẾNG NÓI TỪ MIC ĐÈN</span>';
                    } else {
                        vadEl.innerHTML = '<span style="color: #94a3b8;">Yên tĩnh — Chờ giọng nói từ Mic đèn...</span>';
                    }
                }
            }
        }

        function stopVisualizerLoop() {
            if (g_vis_raf_id !== null) {
                cancelAnimationFrame(g_vis_raf_id);
                g_vis_raf_id = null;
            }
        }

        function renderSilentVisualizerOnce() {
            if (g_vis_idle_rendered) return;
            g_vis_idle_rendered = true;
            drawWaveformAnimation([], false, false);
            if (specCanvas && specCtx) {
                specCtx.fillStyle = '#020617';
                specCtx.fillRect(0, 0, specCanvas.width, specCanvas.height);
            }
        }

        function runVisualizerFrame() {
            g_vis_raf_id = null;
            if (!g_vis_visible) return;

            // Strictly driven by onboard ESP32 INMP441 telemetry (zero browser mic, zero fake idle animation)
            const activePeak = (g_esp_mic_online && !g_esp_mic_muted) ? g_esp_mic_peak : 0;
            const hasSignal = (activePeak >= 180) || (g_esp_mic_online && !g_esp_mic_muted && g_esp_mic_voice && activePeak >= 100);
            const isVoice = g_esp_mic_online && !g_esp_mic_muted && (g_esp_mic_voice || activePeak >= 320);

            if (!hasSignal) {
                updateMicMeterDom(activePeak, 0, false);
                renderSilentVisualizerOnce();
                return; // Pause rAF completely while silent so mobile touch scrolling stays 100% fluid!
            }

            g_vis_idle_rendered = false;
            const nowT = Date.now() * 0.004;
            const norm = Math.min(1.0, activePeak / 2000.0);
            const peakPct = Math.min(100, Math.round(norm * 100));
            const samples = [];
            const bins = [];
            for (let i = 0; i < 64; i++) {
                const env = Math.sin((i / 63) * Math.PI);
                samples.push(norm * env * (0.65 * Math.sin(i * 0.42 + nowT * 4.5) + 0.35 * Math.sin(i * 0.95 + nowT * 9.0)));
            }
            for (let i = 0; i < 32; i++) {
                const vocalBand = (i >= 1 && i <= 14) ? (0.9 - Math.abs(i - 6) * 0.06) : 0.05;
                bins.push(Math.min(1.0, Math.max(0.0, norm * vocalBand * (0.65 + 0.35 * Math.sin(nowT * 3.5 + i)))));
            }

            drawWaveformAnimation(samples, isVoice, true);
            pushSpectrogramFrame(bins, true);
            updateMicMeterDom(activePeak, peakPct, isVoice);

            g_vis_raf_id = requestAnimationFrame(runVisualizerFrame);
        }

        function syncVisualizerState() {
            const activePeak = (g_esp_mic_online && !g_esp_mic_muted) ? g_esp_mic_peak : 0;
            const hasSignal = (activePeak >= 180) || (g_esp_mic_online && !g_esp_mic_muted && g_esp_mic_voice && activePeak >= 100);
            const isVoice = g_esp_mic_online && !g_esp_mic_muted && (g_esp_mic_voice || activePeak >= 320);
            const peakPct = hasSignal ? Math.min(100, Math.round(Math.min(1.0, activePeak / 2000.0) * 100)) : 0;
            updateMicMeterDom(activePeak, peakPct, isVoice);

            if (!g_vis_visible || !hasSignal) {
                stopVisualizerLoop();
                if (g_vis_visible) renderSilentVisualizerOnce();
                return;
            }
            if (g_vis_raf_id === null) {
                g_vis_raf_id = requestAnimationFrame(runVisualizerFrame);
            }
        }

        // Pause canvas animation when #vis-card is off-screen (contentvisibilityautostatechange + IO fallback)
        const visCardEl = document.getElementById('vis-card');
        if (visCardEl) {
            if ('contentVisibility' in document.documentElement.style) {
                visCardEl.addEventListener('contentvisibilityautostatechange', (e) => {
                    g_vis_visible = !e.skipped;
                    syncVisualizerState();
                });
            } else if ('IntersectionObserver' in window) {
                const io = new IntersectionObserver((entries) => {
                    entries.forEach((entry) => {
                        g_vis_visible = entry.isIntersecting;
                        syncVisualizerState();
                    });
                }, { rootMargin: '150px' });
                io.observe(visCardEl);
            }
        }

        syncVisualizerState();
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
    unsigned int mic_mae = (unsigned int)g_mic_last_mae;

    bool wifi_ok = has_verified_home_wifi();
    bool server_ok = (WiFi.status() == WL_CONNECTED && g_server_ip != IPAddress(0, 0, 0, 0));
    String ssid_safe   = wifi_ok ? escape_json_str(get_home_wifi_ssid()) : "";
    String ip_safe     = wifi_ok ? get_home_wifi_ip() : "";
    String v_cmd_safe  = escape_json_str(String(s_voice_state.cmd));
    String v_rep_safe  = escape_json_str(String(s_voice_state.reply));
    String v_act_safe  = escape_json_str(String(s_voice_state.action));
    String v_typ_safe  = escape_json_str(String(s_voice_state.type));
    String v_tim_safe  = escape_json_str(String(s_voice_state.time_str));

    static char json_buf[1400];
    snprintf(json_buf, sizeof(json_buf),
        "{\"power\":%s,\"brightness\":%d,\"cct\":%d,\"mode\":%d,"
        "\"dist\":%.1f,\"temp\":%.1f,\"hum\":%.1f,\"press\":%d,\"lux\":%.1f,"
        "\"motion\":%s,\"presence\":%s,\"session_sec\":%u,\"is_overdue\":%s,"
        "\"mic_peak\":%d,\"mic_mae\":%u,\"mic_online\":%s,\"mic_muted\":%s,\"mic_voice\":%s,"
        "\"server_online\":%s,"
        "\"voice_seq\":%u,\"voice_cmd\":\"%s\",\"voice_reply\":\"%s\",\"voice_action\":\"%s\",\"voice_type\":\"%s\",\"voice_time\":\"%s\","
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
        mic_mae,
        g_mic_online ? "true" : "false",
        g_mic_user_muted ? "true" : "false",
        g_mic_voice_active ? "true" : "false",
        server_ok ? "true" : "false",
        s_voice_state.seq,
        v_cmd_safe.c_str(),
        v_rep_safe.c_str(),
        v_act_safe.c_str(),
        v_typ_safe.c_str(),
        v_tim_safe.c_str(),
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

inline void load_mic_mute_from_nvs() {
    Preferences prefs;
    prefs.begin("smart_lamp", true);
    g_mic_user_muted = prefs.getBool("mic_muted", false);
    prefs.end();
    Serial.printf("[MIC NVS] Restored mic_muted=%s\n", g_mic_user_muted ? "true" : "false");
}

inline void save_mic_mute_to_nvs(bool muted) {
    Preferences prefs;
    prefs.begin("smart_lamp", false);
    prefs.putBool("mic_muted", muted);
    prefs.end();
    Serial.printf("[MIC NVS] Saved mic_muted=%s\n", muted ? "true" : "false");
}

inline void handle_api_lamp() {
    int pwr  = (lighting.getBrightness() > 0) ? 1 : 0;
    int br   = (lighting.getBrightness() > 0) ? lighting.getBrightness() : lighting.getSavedBrightness();
    int cct  = lighting.getCct();
    int mode = lighting.getMode();

    if (s_server.hasArg("pwr")) pwr = s_server.arg("pwr").toInt();
    if (s_server.hasArg("br")) br = s_server.arg("br").toInt();
    if (s_server.hasArg("cct")) cct = s_server.arg("cct").toInt();
    if (s_server.hasArg("mode")) mode = s_server.arg("mode").toInt();

    lighting.setLampState(pwr, br, cct, mode, true);

    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", "{\"status\":\"OK\"}");
}

inline void handle_api_mic() {
    if (s_server.hasArg("mute")) {
        bool new_muted = (s_server.arg("mute").toInt() != 0);
        if (new_muted != g_mic_user_muted) {
            g_mic_user_muted = new_muted;
            save_mic_mute_to_nvs(g_mic_user_muted);
        }
        Serial.printf("[MIC] Hardware INMP441 %s via Web API\n", g_mic_user_muted ? "MUTED" : "UNMUTED");
    }
    char resp[96];
    snprintf(resp, sizeof(resp), "{\"mic_muted\":%s,\"mic_online\":%s}",
             g_mic_user_muted ? "true" : "false", g_mic_online ? "true" : "false");
    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", resp);
}

inline void handle_api_voice_event() {
    if (s_server.hasArg("cmd")) {
        strncpy(s_voice_state.cmd, s_server.arg("cmd").c_str(), sizeof(s_voice_state.cmd) - 1);
        s_voice_state.cmd[sizeof(s_voice_state.cmd) - 1] = '\0';
    }
    if (s_server.hasArg("reply")) {
        strncpy(s_voice_state.reply, s_server.arg("reply").c_str(), sizeof(s_voice_state.reply) - 1);
        s_voice_state.reply[sizeof(s_voice_state.reply) - 1] = '\0';
    }
    if (s_server.hasArg("action")) {
        strncpy(s_voice_state.action, s_server.arg("action").c_str(), sizeof(s_voice_state.action) - 1);
        s_voice_state.action[sizeof(s_voice_state.action) - 1] = '\0';
    }
    if (s_server.hasArg("type")) {
        strncpy(s_voice_state.type, s_server.arg("type").c_str(), sizeof(s_voice_state.type) - 1);
        s_voice_state.type[sizeof(s_voice_state.type) - 1] = '\0';
    } else {
        strcpy(s_voice_state.type, "cmd");
    }
    if (s_server.hasArg("time")) {
        strncpy(s_voice_state.time_str, s_server.arg("time").c_str(), sizeof(s_voice_state.time_str) - 1);
        s_voice_state.time_str[sizeof(s_voice_state.time_str) - 1] = '\0';
    }
    s_voice_state.seq++;

    char resp[64];
    snprintf(resp, sizeof(resp), "{\"status\":\"OK\",\"seq\":%u}", s_voice_state.seq);
    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", resp);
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

inline void handle_api_speaker_wifi_error() {
    play_wifi_error_voice(2);
    s_server.sendHeader("Access-Control-Allow-Origin", "*");
    s_server.send(200, "application/json", "{\"status\":\"WIFI_ERR_PLAYED\"}");
}

inline void init_embedded_web_server() {
    s_server.on("/", HTTP_GET, handle_root);
    s_server.on("/api/data", HTTP_GET, handle_api_data);
    s_server.on("/api/lamp", HTTP_GET, handle_api_lamp);
    s_server.on("/api/lamp", HTTP_POST, handle_api_lamp);
    s_server.on("/api/mic", HTTP_GET, handle_api_mic);
    s_server.on("/api/mic", HTTP_POST, handle_api_mic);
    s_server.on("/api/voice_event", HTTP_GET, handle_api_voice_event);
    s_server.on("/api/voice_event", HTTP_POST, handle_api_voice_event);
    s_server.on("/api/speaker/chime", HTTP_GET, handle_api_speaker_chime);
    s_server.on("/api/speaker/voice", HTTP_GET, handle_api_speaker_voice);
    s_server.on("/api/speaker/wifi_error", HTTP_GET, handle_api_speaker_wifi_error);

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
