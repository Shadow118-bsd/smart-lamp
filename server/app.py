"""
======================================================================================
  SMART DESK LAMP — 1-CLICK LOCAL PC SERVER, AUTO LAN DISCOVERY & VOICE HUB
  Single-Source Hardware Microphone Architecture (INMP441 on Lamp ONLY):
    1. Automatic LAN Discovery: Broadcasts [SHINE_DISCOVER] to UDP 12346
    2. Dynamic Handshake: Pairs with ESP32 upon [SHINE_ACK] -> ESP32 binds g_server_ip
    3. Telemetry Stream Receiver (UDP 12346): Ingests real-time sensor & battery JSON
    4. Hardware Mic Stream Receiver (UDP 12345): Exclusively captures INMP441 16kHz PCM
       (NO laptop mic, NO phone/browser mic)
    5. Alexa-Style Voice Pipeline: Wake-Word -> Vietnamese STT -> Command/Sensor Reply
       -> Chunked UDP 12347 Speaker Streaming (no 1s cap) + ESP32 Dashboard Sync
    6. Local Web Dashboard: http://localhost:8080 (Pure Python stdlib http.server)
======================================================================================
"""

import asyncio
import collections
import io
import json
import math
import os
import re
import socket
import struct
import sys
import threading
import time
import urllib.parse
import urllib.request
import wave
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

# Fix Windows console UTF-8 output cleanly
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Optional voice-processing packages (graceful fallback if running in bare stdlib)
try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

try:
    import speech_recognition as sr
    HAS_SR = True
except ImportError:
    HAS_SR = False

try:
    import miniaudio
    HAS_MINIAUDIO = True
except ImportError:
    HAS_MINIAUDIO = False

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

try:
    import edge_tts
    HAS_EDGE_TTS = True
except ImportError:
    HAS_EDGE_TTS = False

# Configuration & Network Ports
HTTP_PORT = 8080
UDP_AUDIO_PORT = 12345
UDP_DISCOVERY_PORT = 12346
UDP_SPEAKER_PORT = 12347
BROADCAST_IP = "255.255.255.255"
AUDIO_SAMPLE_RATE = 16000

WAKE_WORDS = [
    "hey shine",
    "shine ơi",
    "đèn ơi",
    "ơi đèn",
    "ơi shine",
    "ê shine",
    "hây xai",
    "hê xai",
    "xai ơi",
    "trợ lý ơi",
    "alo đèn",
    "shine",
]

PRESETS = [
    {"name": "Học Tập", "br": 80, "cct": 5000, "mode": 0},
    {"name": "Đọc Sách", "br": 70, "cct": 4000, "mode": 1},
    {"name": "Máy Tính", "br": 40, "cct": 4000, "mode": 2},
    {"name": "Thư Giãn", "br": 35, "cct": 3000, "mode": 3},
    {"name": "Ban Đêm", "br": 10, "cct": 2700, "mode": 4},
    {"name": "Thủ Công", "br": 80, "cct": 4000, "mode": 5},
]

# Shared Global State
g_lock = threading.Lock()
g_speaker_mute_until = 0.0
g_wake_window_until = 0.0
g_voice_seq = 0
g_speaker_lock = threading.Lock()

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
        "session_sec": 0,
        "overdue": False,
        "posture_status": "Chưa có dữ liệu",
        "battery_soc": 100,
        "battery_volts": 5.0,
        "is_charging": False,
        "is_dc": True,
        "lamp_power": 0,
        "brightness": 0,
        "cct": 4000,
        "mode": 0,
    },
    "mic": {
        "source": "INMP441_ONLY",
        "online": False,
        "peak": 0,
        "rms": 0.0,
        "voice_detected": False,
        "last_audio_ts": 0.0,
        "waveform": [0.0] * 64,
        "spectrogram": [0.0] * 32,
    },
    "voice": {
        "seq": 0,
        "status": "ĐANG CHỜ LỆNH",
        "last_cmd": "",
        "last_reply": "Đang lắng nghe trực tiếp từ Micro INMP441 trên đèn.",
        "last_action": "Sẵn sàng",
        "last_type": "idle",
        "last_time": "--:--:--",
        "history": [],
    },
}


def get_local_lan_ip():
    """Detects primary local IPv4 address connected to the LAN."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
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


def classify_posture(dist_cm: float) -> str:
    if dist_cm < 25.0:
        return "CÚI SÁT NGUY HIỂM (<25cm)"
    if dist_cm <= 50.0:
        return "Tư thế chuẩn (25-50cm)"
    return "Ngồi xa (>50cm)"


def check_wake_word(text: str):
    """Strict wake-word detector returning (has_wake, matched_word, remainder)."""
    low = (text or "").strip().lower()
    for w in WAKE_WORDS:
        idx = low.find(w)
        if idx != -1:
            rem = re.sub(r"^[,\.\s\-\?\!:]+", "", low[idx + len(w) :]).strip()
            return True, w, rem
    return False, None, low


def compute_pcm_metrics(pcm_bytes: bytes):
    """Compute peak amplitude, RMS energy, and silent-flat-gated visualizer arrays from 16kHz 16-bit mono PCM."""
    n_samples = len(pcm_bytes) // 2
    if n_samples == 0:
        return 0, 0.0, [0.0] * 64, [0.0] * 32

    if HAS_NUMPY:
        arr = np.frombuffer(pcm_bytes[: n_samples * 2], dtype=np.int16).astype(np.float32)
        peak = int(np.max(np.abs(arr)))
        rms = float(np.sqrt(np.mean(arr * arr)))
        if peak < 180:
            return peak, rms, [0.0] * 64, [0.0] * 32

        # Downsample to 64 waveform points normalized to [-1, 1]
        step = max(1, n_samples // 64)
        wave_pts = [float(max(-1.0, min(1.0, arr[min(n_samples - 1, i * step)] / 4000.0))) for i in range(64)]

        # 32-bin FFT magnitude spectrum
        fft_size = min(256, n_samples)
        window = np.hanning(fft_size)
        spec = np.abs(np.fft.rfft(arr[:fft_size] * window))
        bins = []
        bin_step = max(1, len(spec) // 32)
        for i in range(32):
            seg = spec[i * bin_step : (i + 1) * bin_step]
            mag = float(np.mean(seg)) if len(seg) > 0 else 0.0
            bins.append(min(1.0, max(0.0, mag / 35000.0)))
        return peak, rms, wave_pts, bins

    # Pure Python fallback without numpy
    samples = struct.unpack(f"<{n_samples}h", pcm_bytes[: n_samples * 2])
    peak = max(abs(s) for s in samples)
    rms = math.sqrt(sum(s * s for s in samples) / n_samples)
    if peak < 180:
        return peak, rms, [0.0] * 64, [0.0] * 32
    step = max(1, n_samples // 64)
    wave_pts = [max(-1.0, min(1.0, samples[min(n_samples - 1, i * step)] / 4000.0)) for i in range(64)]
    return peak, rms, wave_pts, [0.0] * 32


def normalize_pcm_for_stt(pcm_bytes: bytes, target_peak: int = 20000, max_gain: float = 10.0) -> bytes:
    """Normalize quiet far-field INMP441 speech cleanly for Vietnamese STT without clipping."""
    n_samples = len(pcm_bytes) // 2
    if n_samples == 0:
        return pcm_bytes
    if HAS_NUMPY:
        arr = np.frombuffer(pcm_bytes[: n_samples * 2], dtype=np.int16).astype(np.float32)
        peak = float(np.max(np.abs(arr)))
        if peak < 10.0:
            return pcm_bytes
        gain = min(max_gain, target_peak / peak)
        out = np.clip(np.round(arr * gain), -32768, 32767).astype(np.int16)
        return out.tobytes()

    samples = struct.unpack(f"<{n_samples}h", pcm_bytes[: n_samples * 2])
    peak = max(abs(s) for s in samples)
    if peak < 10:
        return pcm_bytes
    gain = min(max_gain, target_peak / float(peak))
    scaled = [max(-32768, min(32767, int(s * gain))) for s in samples]
    return struct.pack(f"<{n_samples}h", *scaled)


def synthesize_vietnamese_pcm(text: str) -> bytes:
    """
    Synthesize Vietnamese speech into 16kHz 16-bit mono PCM (attenuated 0.28 + fade-in/out).
    Tries Microsoft Edge Neural TTS first, then automatically falls back to Google Vietnamese TTS.
    """
    clean_text = re.sub(r"\s+", " ", (text or "").strip())
    if not clean_text or not HAS_MINIAUDIO:
        return b""

    mp3_bytes = b""

    # Backend 1: Microsoft Edge Neural TTS
    if HAS_EDGE_TTS:
        try:
            async def _fetch_edge():
                comm = edge_tts.Communicate(clean_text, "vi-VN-HoaiMyNeural", rate="+0%")
                buf = bytearray()
                async for chunk in comm.stream():
                    if chunk.get("type") == "audio":
                        buf.extend(chunk["data"])
                return bytes(buf)

            mp3_bytes = asyncio.run(_fetch_edge())
        except Exception:
            mp3_bytes = b""

    # Backend 2: Google Translate Vietnamese TTS (no clock/token dependency)
    if len(mp3_bytes) < 400:
        try:
            # Split long sentences cleanly if > 180 chars
            chunks = [clean_text[i : i + 180] for i in range(0, len(clean_text), 180)]
            mp3_parts = bytearray()
            for part in chunks:
                q = urllib.parse.urlencode({"ie": "UTF-8", "tl": "vi", "client": "tw-ob", "q": part})
                url = f"https://translate.google.com/translate_tts?{q}"
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=8.0) as resp:
                    if resp.status == 200:
                        mp3_parts.extend(resp.read())
            mp3_bytes = bytes(mp3_parts)
        except Exception as e:
            print(f"[TTS] Fallback Google TTS failed: {e}")
            return b""

    if len(mp3_bytes) < 400:
        return b""

    try:
        decoded = miniaudio.decode(mp3_bytes, nchannels=1, sample_rate=AUDIO_SAMPLE_RATE)
        if HAS_NUMPY:
            raw = np.frombuffer(decoded.samples, dtype=np.int16).astype(np.float32)
            # Trim excess leading/trailing silence
            nz = np.where(np.abs(raw) > 250.0)[0]
            if len(nz) > 0:
                margin = 480
                raw = raw[max(0, int(nz[0]) - margin) : min(len(raw), int(nz[-1]) + margin)]
            peak = float(np.max(np.abs(raw))) if len(raw) > 0 else 1.0
            scale = min(1.0, (32767.0 * 0.28) / max(peak, 1.0))
            clean = raw * scale
            fade_len = min(192, len(clean) // 4)
            if fade_len > 1:
                clean[:fade_len] *= np.linspace(0.0, 1.0, fade_len)
                clean[-fade_len:] *= np.linspace(1.0, 0.0, fade_len)
            return np.clip(np.round(clean), -32768, 32767).astype(np.int16).tobytes()
        return bytes(decoded.samples)
    except Exception as e:
        print(f"[TTS] Audio decode error: {e}")
        return b""


def interpret_vietnamese_command(command_text: str, telemetry: dict):
    """
    Parse Vietnamese smart-lamp command or sensor query.
    Returns dict: {"lamp_cmd": (pwr, br, cct, mode) or None, "action": str, "reply": str}
    """
    cmd = (command_text or "").strip().lower()
    curr_br = int(telemetry.get("brightness", 80) or 80)
    curr_cct = int(telemetry.get("cct", 4000) or 4000)
    curr_mode = int(telemetry.get("mode", 0) or 0)

    # 1. Sensor & Status Queries (using live ESP32 telemetry)
    if any(k in cmd for k in ["nhiệt độ", "độ ẩm", "bao nhiêu độ", "nóng không", "thời tiết phòng"]):
        t = float(telemetry.get("temperature", 0.0))
        h = float(telemetry.get("humidity", 0.0))
        return {
            "lamp_cmd": None,
            "action": f"Đọc cảm biến BME280 ({t:.1f}°C, {h:.0f}%)",
            "reply": f"Nhiệt độ phòng hiện tại là {t:.1f} độ C và độ ẩm là {h:.0f} phần trăm.",
        }

    if any(k in cmd for k in ["tư thế", "khoảng cách", "ngồi gần", "cúi sát", "ngồi đúng"]):
        dist = float(telemetry.get("distance_cm", 0.0))
        if dist < 25.0:
            advice = "Bạn đang cúi quá sát, hãy ngồi thẳng lưng và lùi ra xa hơn nhé."
        elif dist <= 65.0:
            advice = "Tư thế ngồi của bạn đang rất chuẩn, hãy giữ khoảng cách này nhé."
        else:
            advice = "Hiện bạn đang ngồi khá xa bàn học."
        return {
            "lamp_cmd": None,
            "action": f"Kiểm tra tư thế ToF ({dist:.1f} cm)",
            "reply": f"Khoảng cách hiện tại là {dist:.0f} centimet. {advice}",
        }

    if any(k in cmd for k in ["học được bao lâu", "ngồi bao lâu", "thời gian học", "mấy phút rồi"]):
        sec = int(telemetry.get("session_sec", 0))
        mins = sec // 60
        if mins == 0:
            reply = f"Phiên học hiện tại mới bắt đầu được {sec} giây."
        elif mins >= 45:
            reply = f"Bạn đã ngồi học liên tục {mins} phút rồi, nên đứng dậy nghỉ mắt vài phút nhé."
        else:
            reply = f"Bạn đã ngồi học liên tục được {mins} phút trên mục tiêu 45 phút."
        return {
            "lamp_cmd": None,
            "action": f"Đọc bộ đếm thời gian học ({mins} phút)",
            "reply": reply,
        }

    if any(k in cmd for k in ["pin", "còn bao nhiêu phần trăm", "sạc chưa", "nguồn điện"]):
        soc = int(telemetry.get("battery_soc", 100))
        is_dc = bool(telemetry.get("is_dc", True))
        is_chg = bool(telemetry.get("is_charging", False))
        if is_chg:
            reply = f"Pin hiện còn {soc} phần trăm và đang sạc."
        elif is_dc:
            reply = f"Đèn đang dùng nguồn trực tiếp USB C, mức pin dự phòng là {soc} phần trăm."
        else:
            reply = f"Đèn đang chạy bằng pin dự phòng, còn {soc} phần trăm."
        return {
            "lamp_cmd": None,
            "action": f"Đọc nguồn INA219 ({soc}%)",
            "reply": reply,
        }

    if any(k in cmd for k in ["mấy giờ", "bây giờ là mấy giờ", "thời gian hiện tại"]):
        now_hm = time.strftime("%H giờ %M phút")
        return {
            "lamp_cmd": None,
            "action": f"Xem giờ ({time.strftime('%H:%M')})",
            "reply": f"Bây giờ là {now_hm}.",
        }

    # 2. Explicit Brightness Percentage (e.g. "độ sáng 60%", "chỉnh sáng 30 phần trăm")
    m_pct = re.search(r"(\d{1,3})\s*(%|phần trăm)", cmd)
    if m_pct and any(k in cmd for k in ["sáng", "đèn", "mức", "chỉnh", "đặt"]):
        br = max(5, min(100, int(m_pct.group(1))))
        return {
            "lamp_cmd": (1, br, curr_cct, 5),
            "action": f"Chỉnh độ sáng {br}% ({curr_cct}K)",
            "reply": f"Đã chỉnh độ sáng đèn thành {br} phần trăm.",
        }

    # 3. Lighting Presets
    if any(k in cmd for k in ["học bài", "học tập", "chế độ học"]):
        return {
            "lamp_cmd": (1, 80, 5000, 0),
            "action": "Chế độ Học Tập (80%, 5000K)",
            "reply": "Đã chuyển sang chế độ Học Tập với độ sáng 80 phần trăm và ánh sáng trắng 5000K.",
        }

    if any(k in cmd for k in ["đọc sách", "chế độ đọc"]):
        return {
            "lamp_cmd": (1, 70, 4000, 1),
            "action": "Chế độ Đọc Sách (70%, 4000K)",
            "reply": "Đã bật chế độ Đọc Sách ánh sáng trung tính 4000K giúp dịu mắt.",
        }

    if any(k in cmd for k in ["máy tính", "làm việc", "code", "lập trình"]):
        return {
            "lamp_cmd": (1, 40, 4000, 2),
            "action": "Chế độ Máy Tính (40%, 4000K)",
            "reply": "Đã chuyển sang chế độ Máy Tính độ sáng 40 phần trăm để giảm chói màn hình.",
        }

    if any(k in cmd for k in ["thư giãn", "nghỉ ngơi", "chill"]):
        return {
            "lamp_cmd": (1, 35, 3000, 3),
            "action": "Chế độ Thư Giãn (35%, 3000K)",
            "reply": "Đã bật chế độ Thư Giãn với ánh sáng vàng ấm 3000K nhẹ nhàng.",
        }

    if any(k in cmd for k in ["ban đêm", "đèn ngủ", "đi ngủ", "ngủ thôi"]):
        return {
            "lamp_cmd": (1, 10, 2700, 4),
            "action": "Chế độ Ban Đêm (10%, 2700K)",
            "reply": "Đã chuyển sang chế độ Ban Đêm dịu nhẹ 10 phần trăm. Chúc bạn ngủ ngon.",
        }

    # 4. Color Temperature & Brightness Adjustments
    if any(k in cmd for k in ["vàng ấm", "ánh sáng vàng", "màu vàng", "ấm hơn"]):
        br = max(20, curr_br)
        return {
            "lamp_cmd": (1, br, 2700, 5),
            "action": f"Nhiệt màu Vàng Ấm 2700K ({br}%)",
            "reply": "Đã chuyển sang ánh sáng vàng ấm 2700K.",
        }

    if any(k in cmd for k in ["trắng lạnh", "ánh sáng trắng", "màu trắng", "lạnh hơn"]):
        br = max(20, curr_br)
        return {
            "lamp_cmd": (1, br, 6000, 5),
            "action": f"Nhiệt màu Trắng Lạnh 6000K ({br}%)",
            "reply": "Đã chuyển sang ánh sáng trắng sáng 6000K.",
        }

    if any(k in cmd for k in ["tăng sáng", "sáng hơn", "sáng lên", "tăng độ sáng"]):
        br = min(100, max(20, curr_br) + 20)
        return {
            "lamp_cmd": (1, br, curr_cct, 5),
            "action": f"Tăng độ sáng lên {br}%",
            "reply": f"Đã tăng độ sáng đèn lên {br} phần trăm.",
        }

    if any(k in cmd for k in ["giảm sáng", "tối hơn", "giảm độ sáng", "bớt sáng"]):
        br = max(10, curr_br - 20)
        return {
            "lamp_cmd": (1, br, curr_cct, 5),
            "action": f"Giảm độ sáng xuống {br}%",
            "reply": f"Đã giảm độ sáng đèn xuống còn {br} phần trăm.",
        }

    # 5. Power ON / OFF
    if any(k in cmd for k in ["tắt đèn", "tắt đi", "tắt nguồn", "tắt"]):
        return {
            "lamp_cmd": (0, 0, curr_cct, curr_mode),
            "action": "Tắt đèn bàn",
            "reply": "Đã tắt đèn bàn.",
        }

    if any(k in cmd for k in ["bật đèn", "mở đèn", "bật lên", "bật"]):
        br = max(50, curr_br) if curr_br == 0 else curr_br
        return {
            "lamp_cmd": (1, br, curr_cct, curr_mode),
            "action": f"Bật đèn ({br}%, {curr_cct}K)",
            "reply": f"Đã bật đèn ở mức sáng {br} phần trăm.",
        }

    # 6. Optional Local Ollama Fallback (short timeout, never blocks long)
    if HAS_REQUESTS:
        try:
            r = requests.post(
                "http://127.0.0.1:11434/api/generate",
                json={
                    "model": "qwen2.5:1.5b",
                    "prompt": (
                        "Bạn là trợ lý đèn bàn thông minh nói tiếng Việt ngắn gọn tối đa 2 câu, "
                        f"không dùng ký hiệu đặc biệt. Người dùng hỏi: {command_text}"
                    ),
                    "stream": False,
                },
                timeout=3.0,
            )
            if r.status_code == 200:
                ans = (r.json().get("response") or "").strip()
                if ans:
                    return {"lamp_cmd": None, "action": "Trả lời câu hỏi", "reply": ans[:210]}
        except Exception:
            pass

    return {
        "lamp_cmd": None,
        "action": f"Nhận câu nói: {command_text}",
        "reply": "Tôi đã nghe rõ nhưng chưa có lệnh phù hợp. Bạn có thể nói bật đèn, tắt đèn, học bài, đọc sách hoặc hỏi nhiệt độ phòng.",
    }


class LanDiscoveryManager:
    """Manages UDP discovery broadcasts, incoming ACK handshakes, and UDP commands/audio to ESP32."""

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
            self.sock.sendto(cmd_str.encode("utf-8"), (target_ip, UDP_SPEAKER_PORT))
            self.sock.sendto(cmd_str.encode("utf-8"), (target_ip, UDP_DISCOVERY_PORT))
            return True
        except Exception as e:
            print(f"[SERVER] Error sending command to {target_ip}: {e}")
            return False

    def push_voice_event_to_lamp(self, cmd: str, reply: str, action: str, event_type: str, time_str: str):
        """Sync assistant response text to ESP32 embedded dashboard (/api/voice_event)."""
        with g_lock:
            target_ip = g_lamp_state.get("lamp_ip")
        if not target_ip:
            return
        try:
            payload = urllib.parse.urlencode(
                {
                    "cmd": cmd[:90],
                    "reply": reply[:215],
                    "action": action[:90],
                    "type": event_type[:14],
                    "time": time_str[:14],
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"http://{target_ip}/api/voice_event",
                data=payload,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2.0) as _:
                pass
        except Exception as e:
            print(f"[SERVER] Sync /api/voice_event skipped: {e}")

    def stream_pcm_to_lamp_speaker(self, pcm_bytes: bytes):
        """
        Stream arbitrary-length 16kHz 16-bit mono PCM to ESP32 MAX98357A over UDP 12347.
        Chunked pacing (~13ms per 512-byte chunk = 16ms audio) matches ESP32 direct I2S streaming
        with zero 1-second limit and zero buffer underrun/overrun.
        """
        global g_speaker_mute_until
        if not pcm_bytes or len(pcm_bytes) < 4:
            return False
        with g_lock:
            target_ip = g_lamp_state.get("lamp_ip")
        if not target_ip:
            return False

        total_bytes = len(pcm_bytes) & (~1)
        duration_sec = total_bytes / float(AUDIO_SAMPLE_RATE * 2)

        with g_speaker_lock:
            g_speaker_mute_until = time.time() + duration_sec + 1.0
            try:
                header = f"[VOICE_START:{AUDIO_SAMPLE_RATE}:{total_bytes}]\n".encode("utf-8")
                self.sock.sendto(header, (target_ip, UDP_SPEAKER_PORT))
                time.sleep(0.025)

                chunk_size = 512  # 512 bytes = 256 samples = 16.0ms of 16kHz 16-bit mono
                # Pre-fill first 4KB (~128ms) quickly so ESP32 starts I2S cleanly
                prefill_end = min(total_bytes, 4096)
                for offset in range(0, prefill_end, chunk_size):
                    self.sock.sendto(pcm_bytes[offset : min(offset + chunk_size, total_bytes)], (target_ip, UDP_SPEAKER_PORT))
                    time.sleep(0.004)

                # Pace remaining chunks in real time (~13.5ms per 16ms chunk)
                for offset in range(prefill_end, total_bytes, chunk_size):
                    self.sock.sendto(pcm_bytes[offset : min(offset + chunk_size, total_bytes)], (target_ip, UDP_SPEAKER_PORT))
                    time.sleep(0.0135)

                print(f"[SPEAKER UDP] Streamed {total_bytes} bytes ({duration_sec:.2f}s) to {target_ip}:{UDP_SPEAKER_PORT}")
                return True
            except Exception as e:
                print(f"[SPEAKER UDP] Stream error: {e}")
                return False

    def discovery_worker(self):
        """Periodically broadcasts discovery until paired, then maintains periodic sync."""
        while self.running:
            with g_lock:
                connected = g_lamp_state["is_connected"]
                last_seen = g_lamp_state["last_seen_ts"]

            if connected and (time.time() - last_seen > 8):
                with g_lock:
                    g_lamp_state["is_connected"] = False
                print("[SERVER] Lamp heartbeat timed out (>8s) -> Marked as Offline.")

            self.send_discover_broadcast()
            interval = 8.0 if connected else 2.5
            time.sleep(interval)


def record_and_broadcast_voice_event(lan_mgr, cmd: str, reply: str, action: str, event_type: str, speak: bool = True):
    """Store reply in PC Hub state, sync to ESP32 QR dashboard, and optionally stream TTS to lamp speaker."""
    global g_voice_seq
    time_str = time.strftime("%H:%M:%S")
    with g_lock:
        g_voice_seq += 1
        seq = g_voice_seq
        g_lamp_state["voice"]["seq"] = seq
        g_lamp_state["voice"]["status"] = "ĐANG CHỜ LỆNH" if event_type == "wake" else (
            "ĐÃ PHẢN HỒI" if event_type == "cmd" else "BỎ QUA"
        )
        if event_type != "ignore":
            g_lamp_state["voice"]["last_cmd"] = cmd
            g_lamp_state["voice"]["last_reply"] = reply
            g_lamp_state["voice"]["last_action"] = action
            g_lamp_state["voice"]["last_type"] = event_type
            g_lamp_state["voice"]["last_time"] = time_str
        g_lamp_state["voice"]["history"].insert(
            0,
            {
                "seq": seq,
                "time": time_str,
                "cmd": cmd,
                "reply": reply,
                "action": action,
                "type": event_type,
            },
        )
        g_lamp_state["voice"]["history"] = g_lamp_state["voice"]["history"][:20]

    # Push text reply to ESP32 embedded web dashboard in background
    threading.Thread(
        target=lan_mgr.push_voice_event_to_lamp,
        args=(cmd, reply, action, event_type, time_str),
        daemon=True,
    ).start()

    if speak and reply:
        def _speak_worker():
            pcm = synthesize_vietnamese_pcm(reply)
            if pcm:
                lan_mgr.stream_pcm_to_lamp_speaker(pcm)
            else:
                lan_mgr.send_lamp_command("PLAY_CHIME")

        threading.Thread(target=_speak_worker, daemon=True).start()


def handle_recognized_speech_text(lan_mgr, raw_text: str, force_command: bool = False):
    """Apply Alexa-style wake-word gating, execute lamp command, and stream reply to lamp speaker."""
    global g_wake_window_until
    now = time.time()
    text = (raw_text or "").strip()
    if not text:
        return

    has_wake, wake_word, remainder = check_wake_word(text)
    in_wake_window = (now < g_wake_window_until) or force_command

    if has_wake and not remainder and not force_command:
        g_wake_window_until = now + 8.0
        lan_mgr.send_lamp_command("PLAY_CHIME")
        record_and_broadcast_voice_event(
            lan_mgr,
            cmd=text,
            reply="Tôi đang nghe, bạn cần điều khiển gì?",
            action=f"Nhận từ khóa '{wake_word}' — Chờ lệnh (8s)",
            event_type="wake",
            speak=False,
        )
        print(f"[VOICE] Wake word detected: '{wake_word}' -> Listening window 8s")
        return

    if has_wake or in_wake_window:
        g_wake_window_until = 0.0
        target_cmd = remainder if (has_wake and remainder) else text
        with g_lock:
            telemetry_copy = dict(g_lamp_state["telemetry"])
        result = interpret_vietnamese_command(target_cmd, telemetry_copy)

        if result["lamp_cmd"] is not None:
            pwr, br, cct, md = result["lamp_cmd"]
            lan_mgr.send_lamp_command(f"[SET_LAMP:{pwr}:{br}:{cct}:{md}]")
            with g_lock:
                g_lamp_state["telemetry"]["lamp_power"] = pwr
                g_lamp_state["telemetry"]["brightness"] = br
                g_lamp_state["telemetry"]["cct"] = cct
                g_lamp_state["telemetry"]["mode"] = md

        record_and_broadcast_voice_event(
            lan_mgr,
            cmd=text,
            reply=result["reply"],
            action=result["action"],
            event_type="cmd",
            speak=True,
        )
        print(f"[VOICE] Executed '{text}' -> {result['action']} | Reply: {result['reply']}")
    else:
        record_and_broadcast_voice_event(
            lan_mgr,
            cmd=text,
            reply="",
            action="Bỏ qua — Không có từ khóa đánh thức ('Hey Shine' / 'Đèn ơi')",
            event_type="ignore",
            speak=False,
        )
        print(f"[VOICE] Ignored casual speech (no wake word): '{text}'")


def process_inmp441_utterance(lan_mgr, raw_pcm: bytes):
    """Run Vietnamese STT on a captured INMP441 utterance from ESP32."""
    if not HAS_SR:
        print("[VOICE] speech_recognition not installed; cannot transcribe INMP441 utterance.")
        return

    norm_pcm = normalize_pcm_for_stt(raw_pcm)
    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(AUDIO_SAMPLE_RATE)
        wf.writeframes(norm_pcm)
    wav_buf.seek(0)

    recognizer = sr.Recognizer()
    try:
        with sr.AudioFile(wav_buf) as source:
            audio_data = recognizer.record(source)
        text = recognizer.recognize_google(audio_data, language="vi-VN")
        if text:
            print(f"[STT INMP441] Recognized: '{text}'")
            handle_recognized_speech_text(lan_mgr, text)
    except sr.UnknownValueError:
        pass
    except Exception as e:
        print(f"[STT INMP441] Recognition error: {e}")


def udp_audio_receiver(lan_mgr):
    """
    Listens EXCLUSIVELY on UDP 12345 for 16kHz 16-bit mono PCM streamed from ESP32 INMP441.
    Never opens laptop or browser microphone.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    except Exception:
        pass
    sock.bind(("0.0.0.0", UDP_AUDIO_PORT))
    sock.settimeout(0.5)
    print(f"[SERVER] Hardware INMP441 Audio Listener bound to UDP port {UDP_AUDIO_PORT} (Single Mic Mode)")

    pre_roll = collections.deque(maxlen=8)
    speech_buf = bytearray()
    is_speaking = False
    silence_pkts = 0
    speech_start_ts = 0.0

    while True:
        try:
            data, addr = sock.recvfrom(2048)
        except socket.timeout:
            now = time.time()
            # Reset visualizer to flat silence if no audio packet arrived recently
            with g_lock:
                if now - g_lamp_state["mic"]["last_audio_ts"] > 0.8:
                    g_lamp_state["mic"]["peak"] = 0
                    g_lamp_state["mic"]["rms"] = 0.0
                    g_lamp_state["mic"]["voice_detected"] = False
                    g_lamp_state["mic"]["waveform"] = [0.0] * 64
                    g_lamp_state["mic"]["spectrogram"] = [0.0] * 32
            # Flush active utterance cleanly if ESP32 stopped streaming after voice hangover
            if is_speaking and (now - speech_start_ts >= 0.45):
                payload = bytes(speech_buf)
                speech_buf.clear()
                is_speaking = False
                silence_pkts = 0
                if len(payload) >= int(AUDIO_SAMPLE_RATE * 2 * 0.38):
                    threading.Thread(target=process_inmp441_utterance, args=(lan_mgr, payload), daemon=True).start()
            continue
        except Exception:
            time.sleep(0.1)
            continue

        if not data:
            continue

        now = time.time()
        if now < g_speaker_mute_until:
            # Drop self-echo while lamp speaker is playing
            is_speaking = False
            speech_buf.clear()
            continue

        peak, rms, wave_pts, spec_bins = compute_pcm_metrics(data)
        is_voice = (peak >= 420 and rms >= 22.0) or (rms >= 38.0)

        with g_lock:
            g_lamp_state["is_connected"] = True
            if not g_lamp_state["lamp_ip"]:
                g_lamp_state["lamp_ip"] = addr[0]
            g_lamp_state["last_seen_ts"] = now
            g_lamp_state["mic"]["online"] = True
            g_lamp_state["mic"]["peak"] = peak
            g_lamp_state["mic"]["rms"] = round(rms, 1)
            g_lamp_state["mic"]["voice_detected"] = is_voice
            g_lamp_state["mic"]["last_audio_ts"] = now
            g_lamp_state["mic"]["waveform"] = wave_pts
            g_lamp_state["mic"]["spectrogram"] = spec_bins

        if not is_speaking:
            pre_roll.append(data)
            if is_voice:
                is_speaking = True
                speech_start_ts = now
                speech_buf.clear()
                for pr in pre_roll:
                    speech_buf.extend(pr)
                speech_buf.extend(data)
                silence_pkts = 0
        else:
            speech_buf.extend(data)
            if is_voice:
                silence_pkts = 0
            else:
                silence_pkts += 1

            dur = now - speech_start_ts
            if (silence_pkts >= 18 and dur >= 0.45) or (dur >= 6.5):
                payload = bytes(speech_buf)
                speech_buf.clear()
                is_speaking = False
                silence_pkts = 0
                if len(payload) >= int(AUDIO_SAMPLE_RATE * 2 * 0.38):
                    threading.Thread(target=process_inmp441_utterance, args=(lan_mgr, payload), daemon=True).start()


def udp_telemetry_listener(lan_mgr):
    """Listens on UDP 12346 for [SHINE_ACK:...] and real-time sensor/battery telemetry packets."""
    listen_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    except Exception:
        pass
    listen_sock.bind(("0.0.0.0", UDP_DISCOVERY_PORT))
    print(f"[SERVER] UDP Telemetry & Discovery Listener bound to port {UDP_DISCOVERY_PORT}")

    while True:
        try:
            data, addr = listen_sock.recvfrom(2048)
            sender_ip = addr[0]
            text = data.decode("utf-8", errors="ignore").strip()

            now = time.time()
            if text.startswith("[SHINE_ACK:"):
                content = text[11:-1]
                parts = dict(kv.split("=", 1) for kv in content.split(",") if "=" in kv)

                with g_lock:
                    g_lamp_state["is_connected"] = True
                    g_lamp_state["lamp_ip"] = parts.get("ip", sender_ip)
                    g_lamp_state["lamp_mac"] = parts.get("mac", "Unknown")
                    g_lamp_state["last_seen_ts"] = now
                print(f"[SERVER] Handshake Success! Paired with Smart Lamp at {sender_ip} (MAC: {parts.get('mac')})")

            elif text.startswith("[JSON:") or text.startswith("{"):
                json_str = text[6:] if text.startswith("[JSON:") else text
                if json_str.endswith("]"):
                    json_str = json_str[:-1]
                try:
                    obj = json.loads(json_str)
                    with g_lock:
                        g_lamp_state["is_connected"] = True
                        g_lamp_state["lamp_ip"] = sender_ip
                        g_lamp_state["last_seen_ts"] = now

                        # Handle nested ESP32 POWER_TELEMETRY schema
                        if "battery" in obj and isinstance(obj["battery"], dict):
                            bat = obj["battery"]
                            g_lamp_state["telemetry"]["battery_soc"] = int(bat.get("percent", 100))
                            g_lamp_state["telemetry"]["battery_volts"] = float(bat.get("voltage_v", 5.0))
                            g_lamp_state["telemetry"]["is_charging"] = bool(bat.get("is_charging", False))
                            g_lamp_state["telemetry"]["is_dc"] = bat.get("power_source", "DIRECT_DC") != "BATTERY"

                        # Handle nested ESP32 SENSOR_TELEMETRY schema
                        if "vl53l0x" in obj and isinstance(obj["vl53l0x"], dict):
                            dist = float(obj["vl53l0x"].get("distance_cm", 45.0))
                            g_lamp_state["telemetry"]["distance_cm"] = dist
                            g_lamp_state["telemetry"]["posture_status"] = classify_posture(dist)
                        elif "dist_cm" in obj or "dist" in obj:
                            dist = float(obj.get("dist_cm", obj.get("dist", 45.0)))
                            g_lamp_state["telemetry"]["distance_cm"] = dist
                            g_lamp_state["telemetry"]["posture_status"] = classify_posture(dist)

                        if "bme280" in obj and isinstance(obj["bme280"], dict):
                            bme = obj["bme280"]
                            g_lamp_state["telemetry"]["temperature"] = float(bme.get("temp_c", 0.0))
                            g_lamp_state["telemetry"]["humidity"] = float(bme.get("humidity_pct", 0.0))
                            g_lamp_state["telemetry"]["pressure"] = float(bme.get("pressure_hpa", 0.0))
                        else:
                            if "temp" in obj:
                                g_lamp_state["telemetry"]["temperature"] = float(obj.get("temp", 0.0))
                            if "hum" in obj:
                                g_lamp_state["telemetry"]["humidity"] = float(obj.get("hum", 0.0))
                            if "press" in obj:
                                g_lamp_state["telemetry"]["pressure"] = float(obj.get("press", 0.0))

                        if "bh1750" in obj and isinstance(obj["bh1750"], dict):
                            g_lamp_state["telemetry"]["lux"] = float(obj["bh1750"].get("lux", 0.0))
                        elif "lux" in obj:
                            g_lamp_state["telemetry"]["lux"] = float(obj.get("lux", 0.0))

                        if "pir" in obj and isinstance(obj["pir"], dict):
                            pir = obj["pir"]
                            g_lamp_state["telemetry"]["presence"] = bool(pir.get("presence", False))
                            g_lamp_state["telemetry"]["session_sec"] = int(pir.get("session_sec", 0))
                            g_lamp_state["telemetry"]["overdue"] = bool(pir.get("is_overdue", False))
                        else:
                            if "presence" in obj:
                                g_lamp_state["telemetry"]["presence"] = bool(obj.get("presence", False))
                            if "overdue" in obj:
                                g_lamp_state["telemetry"]["overdue"] = bool(obj.get("overdue", False))

                        if "mic" in obj and isinstance(obj["mic"], dict):
                            g_lamp_state["mic"]["online"] = obj["mic"].get("status") == "ONLINE"

                        if "pwr" in obj:
                            g_lamp_state["telemetry"]["lamp_power"] = obj["pwr"]
                        if "br" in obj:
                            g_lamp_state["telemetry"]["brightness"] = obj["br"]
                        if "cct" in obj:
                            g_lamp_state["telemetry"]["cct"] = obj["cct"]
                        if "mode" in obj:
                            g_lamp_state["telemetry"]["mode"] = obj["mode"]
                except Exception:
                    pass

            elif text.startswith("[BAT_JSON:") or "soc" in text:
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

        except Exception:
            time.sleep(0.1)


# Clean Commercial Single-Page Local Hub Dashboard (Zero emojis, Zero "AI" demo marks, INMP441 ONLY)
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Đèn Bàn Thông Minh — Local Control Hub</title>
    <style>
        :root {
            --primary: #38bdf8;
            --accent: #34d399;
            --danger: #f87171;
            --warning: #fbbf24;
            --bg: #0b0f19;
            --card-bg: rgba(22, 30, 49, 0.78);
            --card-border: rgba(255, 255, 255, 0.08);
            --text-main: #f8fafc;
            --text-sub: #94a3b8;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        body { background: radial-gradient(circle at top right, #1e293b, #0b0f19 65%); color: var(--text-main); min-height: 100vh; padding: 24px 16px; }
        .container { max-width: 960px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
        .header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
        .title-group h1 { font-size: 1.5rem; font-weight: 800; letter-spacing: 0.4px; }
        .title-group p { font-size: 0.85rem; color: var(--text-sub); margin-top: 4px; }
        .badge { padding: 6px 14px; border-radius: 999px; font-size: 0.8rem; font-weight: 700; display: inline-flex; align-items: center; gap: 6px; }
        .badge-online { background: rgba(52, 211, 153, 0.14); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.35); }
        .badge-offline { background: rgba(248, 113, 113, 0.14); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.35); }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
        .card { background: var(--card-bg); border: 1px solid var(--card-border); border-radius: 16px; padding: 18px; backdrop-filter: blur(12px); }
        .card-header { font-size: 0.85rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.6px; color: var(--text-sub); margin-bottom: 14px; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
        .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
        .stat-box { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06); padding: 12px; border-radius: 12px; }
        .stat-label { font-size: 0.75rem; color: var(--text-sub); }
        .stat-val { font-size: 1.35rem; font-weight: 800; margin-top: 4px; }
        .stat-val span { font-size: 0.8rem; font-weight: 500; color: var(--text-sub); }
        .posture-banner { margin-top: 12px; padding: 10px 12px; border-radius: 12px; font-size: 0.88rem; font-weight: 700; text-align: center; }
        .posture-ok { background: rgba(52, 211, 153, 0.14); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.3); }
        .posture-warn { background: rgba(248, 113, 113, 0.18); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.4); }
        .control-row { margin-bottom: 14px; }
        .control-row label { display: flex; justify-content: space-between; font-size: 0.82rem; color: var(--text-sub); margin-bottom: 6px; }
        input[type="range"] { width: 100%; height: 8px; border-radius: 4px; background: rgba(255,255,255,0.12); outline: none; -webkit-appearance: none; }
        input[type="range"]::-webkit-slider-thumb { -webkit-appearance: none; width: 20px; height: 20px; border-radius: 50%; background: #ffffff; cursor: pointer; }
        .btn-group { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
        .btn { padding: 8px 14px; border-radius: 10px; border: 1px solid var(--card-border); font-size: 0.82rem; font-weight: 600; cursor: pointer; background: rgba(255,255,255,0.06); color: var(--text-main); }
        .btn:hover { background: rgba(255,255,255,0.14); }
        .btn-power { background: rgba(248, 113, 113, 0.18); border-color: rgba(248, 113, 113, 0.4); color: #f87171; }
        .btn-power.active { background: rgba(52, 211, 153, 0.22); border-color: #34d399; color: #34d399; }
        .reply-bubble { background: rgba(15, 23, 42, 0.85); border: 1px solid rgba(52, 211, 153, 0.28); border-left: 4px solid var(--accent); border-radius: 12px; padding: 14px; }
        .reply-text { font-size: 1rem; font-weight: 600; line-height: 1.5; margin-top: 4px; }
        .reply-meta { font-size: 0.78rem; color: var(--text-sub); margin-top: 8px; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
        canvas { width: 100%; display: block; background: #020617; border: 1px solid #1e293b; border-radius: 10px; }
        .cmd-form { display: flex; gap: 8px; margin-top: 12px; }
        .cmd-input { flex: 1; padding: 9px 12px; border-radius: 10px; border: 1px solid var(--card-border); background: #020617; color: var(--text-main); font-size: 0.85rem; }
        .hist-list { list-style: none; display: flex; flex-direction: column; gap: 8px; max-height: 200px; overflow-y: auto; margin-top: 12px; }
        .hist-item { background: rgba(15, 23, 42, 0.75); border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; padding: 9px 12px; font-size: 0.82rem; }
        .footer { text-align: center; font-size: 0.75rem; color: var(--text-sub); margin-top: 8px; }
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <div class="title-group">
                <h1>SMART LAMP — Local Control Hub</h1>
                <p>Thu âm duy nhất từ Micro INMP441 trên đèn • Truyền phát giọng nói qua mạng LAN</p>
            </div>
            <div id="statusBadge" class="badge badge-offline">Đang tìm kiếm đèn...</div>
        </header>

        <div class="grid">
            <div class="card">
                <div class="card-header">
                    <span>Cảm Biến &amp; Tư Thế</span>
                    <span id="lampIpText" style="font-size: 0.75rem;">IP: --</span>
                </div>
                <div class="stat-grid">
                    <div class="stat-box"><div class="stat-label">Khoảng cách ToF</div><div class="stat-val" id="valDist">-- <span>cm</span></div></div>
                    <div class="stat-box"><div class="stat-label">Độ sáng Lux</div><div class="stat-val" id="valLux">-- <span>lux</span></div></div>
                    <div class="stat-box"><div class="stat-label">Nhiệt độ</div><div class="stat-val" id="valTemp">-- <span>°C</span></div></div>
                    <div class="stat-box"><div class="stat-label">Độ ẩm</div><div class="stat-val" id="valHum">-- <span>%</span></div></div>
                </div>
                <div id="postureBanner" class="posture-banner posture-ok">Đang đồng bộ dữ liệu...</div>
            </div>

            <div class="card">
                <div class="card-header">
                    <span>Điều Khiển Đèn Bàn</span>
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
                <div class="btn-group">
                    <button class="btn" onclick="applyPreset(80, 5000, 0)">Học Tập</button>
                    <button class="btn" onclick="applyPreset(70, 4000, 1)">Đọc Sách</button>
                    <button class="btn" onclick="applyPreset(40, 4000, 2)">Máy Tính</button>
                    <button class="btn" onclick="applyPreset(35, 3000, 3)">Thư Giãn</button>
                    <button class="btn" onclick="applyPreset(10, 2700, 4)">Ban Đêm</button>
                    <button class="btn" onclick="triggerChime()">Test Loa</button>
                </div>
            </div>
        </div>

        <!-- Phản Hồi Từ Trợ Lý & Mic INMP441 -->
        <div class="card" style="border-color: rgba(52, 211, 153, 0.35);">
            <div class="card-header">
                <span>Phản Hồi Từ Trợ Lý (Nguồn thu: Micro INMP441 trên đèn)</span>
                <span id="voiceStatusPill" style="color: var(--accent);">ĐANG CHỜ LỆNH</span>
            </div>
            <div class="reply-bubble">
                <div style="font-size: 0.78rem; color: var(--text-sub);">Lệnh vừa nhận: <strong id="replyCmd" style="color:#f8fafc;">Chưa có</strong></div>
                <div class="reply-text" id="replyText">Đang lắng nghe trực tiếp từ Micro INMP441 trên đèn.</div>
                <div class="reply-meta">
                    <span id="replyAction">Thực thi: Sẵn sàng</span>
                    <span id="replyTime">--:--:--</span>
                </div>
            </div>
            <form class="cmd-form" onsubmit="sendTestVoiceCmd(event)">
                <input id="testCmdInput" class="cmd-input" type="text" placeholder="Gửi thử câu lệnh văn bản để kiểm tra phản hồi loa &amp; Dashboard (vd: Đèn ơi, nhiệt độ phòng bao nhiêu?)">
                <button type="submit" class="btn" style="background: rgba(52, 211, 153, 0.2); border-color: #34d399; color: #d1fae5;">Gửi thử</button>
            </form>
            <ul class="hist-list" id="voiceHistList"></ul>
        </div>

        <!-- Oscilloscope Mic INMP441 (Phẳng yên tĩnh khi không có âm thanh) -->
        <div class="card">
            <div class="card-header">
                <span>Tín Hiệu Micro INMP441 (UDP 12345 • Không dùng mic laptop)</span>
                <span id="micPeakText" style="font-family: Consolas, monospace;">Peak: 0 | RMS: 0.0</span>
            </div>
            <canvas id="waveCanvas" width="880" height="72"></canvas>
        </div>

        <div class="card">
            <div class="card-header">
                <span>Trạng Thái Nguồn &amp; Hệ Thống</span>
                <span id="pinText" style="color: var(--accent);">Nguồn Trực Tiếp DC</span>
            </div>
            <div style="display: flex; gap: 20px; align-items: center; flex-wrap: wrap; font-size: 0.9rem;">
                <div>Pin: <strong id="valBatSoc" style="color: #34d399;">100%</strong> (<span id="valBatV">5.00</span>V)</div>
                <div>Hiện diện PIR: <strong id="valPir">Bàn trống</strong></div>
                <div>Cảnh báo học &gt;45m: <strong id="valOverdue" style="color: #34d399;">Bình thường</strong></div>
            </div>
        </div>

        <div class="footer">Smart Desk Lamp Local LAN Hub • Port 8080 • INMP441 Single Hardware Mic Mode</div>
    </div>

    <script>
        let currentPower = 0;
        let isSliding = false;
        const wCanvas = document.getElementById('waveCanvas');
        const wCtx = wCanvas.getContext('2d');

        function drawWaveform(samples, peak) {
            const w = wCanvas.width, h = wCanvas.height;
            wCtx.fillStyle = '#020617';
            wCtx.fillRect(0, 0, w, h);
            wCtx.strokeStyle = '#1e293b';
            wCtx.lineWidth = 1;
            wCtx.beginPath(); wCtx.moveTo(0, h / 2); wCtx.lineTo(w, h / 2); wCtx.stroke();

            if (!samples || peak < 180) {
                wCtx.strokeStyle = 'rgba(56, 189, 248, 0.35)';
                wCtx.lineWidth = 1.6;
                wCtx.beginPath(); wCtx.moveTo(0, h / 2); wCtx.lineTo(w, h / 2); wCtx.stroke();
                return;
            }
            wCtx.strokeStyle = '#38bdf8';
            wCtx.lineWidth = 2;
            wCtx.beginPath();
            const step = w / (samples.length - 1);
            for (let i = 0; i < samples.length; i++) {
                const y = (h / 2) - samples[i] * (h * 0.44);
                if (i === 0) wCtx.moveTo(0, y);
                else wCtx.lineTo(i * step, y);
            }
            wCtx.stroke();
        }

        async function fetchStatus() {
            try {
                const res = await fetch('/api/status');
                const data = await res.json();

                const badge = document.getElementById('statusBadge');
                const lampIp = document.getElementById('lampIpText');
                if (data.is_connected) {
                    badge.className = "badge badge-online";
                    badge.innerText = `Đã kết nối (${data.lamp_ip})`;
                    lampIp.innerText = `IP: ${data.lamp_ip}`;
                } else {
                    badge.className = "badge badge-offline";
                    badge.innerText = "Đang tìm kiếm đèn...";
                    lampIp.innerText = "IP: --";
                }

                const t = data.telemetry;
                document.getElementById('valDist').innerHTML = `${t.distance_cm.toFixed(1)} <span>cm</span>`;
                document.getElementById('valLux').innerHTML = `${t.lux.toFixed(0)} <span>lux</span>`;
                document.getElementById('valTemp').innerHTML = `${t.temperature.toFixed(1)} <span>°C</span>`;
                document.getElementById('valHum').innerHTML = `${t.humidity.toFixed(0)} <span>%</span>`;

                const pb = document.getElementById('postureBanner');
                pb.innerText = t.posture_status;
                pb.className = (t.distance_cm < 25.0 && t.presence) ? "posture-banner posture-warn" : "posture-banner posture-ok";

                document.getElementById('valBatSoc').innerText = `${t.battery_soc}%`;
                document.getElementById('valBatV').innerText = t.battery_volts.toFixed(2);
                document.getElementById('pinText').innerText = t.is_charging ? "Đang sạc pin" : (t.is_dc ? "Nguồn Trực Tiếp USB-C" : "Đang dùng Pin");
                document.getElementById('valPir').innerText = t.presence ? "Phát hiện có người" : "Bàn trống";
                document.getElementById('valOverdue').innerText = t.overdue ? "CẦN NGHỈ NGƠI (>45m)" : "Bình thường";
                document.getElementById('valOverdue').style.color = t.overdue ? "#f87171" : "#34d399";

                if (!isSliding) {
                    currentPower = t.lamp_power > 0 || t.brightness > 0 ? 1 : 0;
                    const pBtn = document.getElementById('btnPower');
                    pBtn.className = currentPower ? "btn btn-power active" : "btn btn-power";
                    pBtn.innerText = currentPower ? "Nguồn: BẬT" : "Nguồn: TẮT";
                    document.getElementById('sliderBr').value = t.brightness;
                    document.getElementById('valBrText').innerText = `${t.brightness}%`;
                    document.getElementById('sliderCct').value = t.cct;
                    document.getElementById('valCctText').innerText = `${t.cct}K`;
                }

                // INMP441 Mic visualizer
                const m = data.mic;
                document.getElementById('micPeakText').innerText = `Peak: ${m.peak} | RMS: ${m.rms.toFixed(1)}`;
                drawWaveform(m.waveform, m.peak);

                // Assistant reply card
                const v = data.voice;
                document.getElementById('voiceStatusPill').innerText = v.status;
                document.getElementById('replyCmd').innerText = v.last_cmd ? `"${v.last_cmd}"` : "Chưa có";
                document.getElementById('replyText').innerText = v.last_reply;
                document.getElementById('replyAction').innerText = `Thực thi: ${v.last_action}`;
                document.getElementById('replyTime').innerText = v.last_time;

                const hList = document.getElementById('voiceHistList');
                hList.innerHTML = (v.history || []).slice(0, 6).map(it =>
                    `<li class="hist-item"><div style="color:#94a3b8;font-size:0.75rem;">${it.time} • ${it.action}</div><div><strong>"${it.cmd}"</strong></div>${it.reply ? `<div style="color:#34d399;margin-top:2px;">→ ${it.reply}</div>` : ''}</li>`
                ).join('');
            } catch (err) {}
        }

        function onSlideChange() {
            isSliding = true;
            const br = parseInt(document.getElementById('sliderBr').value);
            const cct = parseInt(document.getElementById('sliderCct').value);
            document.getElementById('valBrText').innerText = `${br}%`;
            document.getElementById('valCctText').innerText = `${cct}K`;
            currentPower = br > 0 ? 1 : 0;
            sendControl(currentPower, br, cct, 5);
            setTimeout(() => { isSliding = false; }, 800);
        }

        function togglePower() {
            currentPower = currentPower ? 0 : 1;
            const br = currentPower ? 80 : 0;
            const cct = parseInt(document.getElementById('sliderCct').value);
            sendControl(currentPower, br, cct, 0);
        }

        function applyPreset(br, cct, mode) {
            currentPower = 1;
            sendControl(1, br, cct, mode);
        }

        async function sendControl(pwr, br, cct, md) {
            try {
                await fetch('/api/control', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ power: pwr, brightness: br, cct: cct, mode: md })
                });
            } catch (e) {}
        }

        async function triggerChime() {
            try { await fetch('/api/chime', { method: 'POST' }); } catch (e) {}
        }

        async function sendTestVoiceCmd(ev) {
            ev.preventDefault();
            const inp = document.getElementById('testCmdInput');
            const txt = inp.value.trim();
            if (!txt) return;
            inp.value = '';
            try {
                await fetch('/api/test_voice_cmd', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ text: txt })
                });
            } catch (e) {}
        }

        drawWaveform([], 0);
        setInterval(fetchStatus, 250);
        fetchStatus();
    </script>
</body>
</html>
"""


class LocalHubRequestHandler(BaseHTTPRequestHandler):
    """Handles REST API and UI requests."""

    lan_mgr = None

    def log_message(self, format, *args):
        return

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/" or url.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(DASHBOARD_HTML.encode("utf-8"))

        elif url.path == "/api/status":
            with g_lock:
                resp = json.dumps(g_lamp_state, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp)

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else ""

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
            except Exception:
                self.send_response(400)
                self.end_headers()

        elif url.path == "/api/chime":
            if self.lan_mgr:
                self.lan_mgr.send_lamp_command("PLAY_CHIME")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"chime_triggered"}')

        elif url.path == "/api/test_voice_cmd":
            try:
                data = json.loads(body)
                txt = (data.get("text") or "").strip()
                if txt and self.lan_mgr:
                    threading.Thread(
                        target=handle_recognized_speech_text,
                        args=(self.lan_mgr, txt, True),
                        daemon=True,
                    ).start()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"dispatched"}')
            except Exception:
                self.send_response(400)
                self.end_headers()

        else:
            self.send_response(404)
            self.end_headers()


def main():
    print("*" * 72)
    print("   SMART DESK LAMP — LOCAL LAN HUB & INMP441 VOICE ASSISTANT SERVER")
    print("*" * 72)

    local_ip = get_local_lan_ip()
    print(f"[SERVER] Local PC IP: {local_ip}")
    print(f"[SERVER] STT={HAS_SR} | TTS(Edge={HAS_EDGE_TTS}, Google=True) | AudioDecode={HAS_MINIAUDIO} | NumPy={HAS_NUMPY}")

    lan_mgr = LanDiscoveryManager()
    LocalHubRequestHandler.lan_mgr = lan_mgr

    threading.Thread(target=udp_telemetry_listener, args=(lan_mgr,), daemon=True).start()
    threading.Thread(target=udp_audio_receiver, args=(lan_mgr,), daemon=True).start()
    threading.Thread(target=lan_mgr.discovery_worker, daemon=True).start()

    httpd = HTTPServer(("0.0.0.0", HTTP_PORT), LocalHubRequestHandler)
    dashboard_url = f"http://localhost:{HTTP_PORT}"
    print(f"[SERVER] Web Dashboard ONLINE at: {dashboard_url} (or http://{local_ip}:{HTTP_PORT})")
    print("[SERVER] Single Hardware Mic Mode ACTIVE: Listening ONLY to ESP32 INMP441 on UDP 12345!")

    try:
        webbrowser.open(dashboard_url)
    except Exception:
        pass

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down cleanly.")
        httpd.server_close()


if __name__ == "__main__":
    main()
