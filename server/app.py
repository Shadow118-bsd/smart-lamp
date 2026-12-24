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
import ipaddress
import json
import math
import os
import queue
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import wave
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

# Fix Windows console UTF-8 output cleanly
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Limit BLAS thread pools to 1 before importing numpy (cuts ~600MB virtual commit on 20-thread CPUs!)
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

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
g_followup_window_until = 0.0    # Auto 6s multi-turn follow-up window after assistant speaks
g_ptt_listen_until = 0.0         # Push-to-Talk active capture window (bypasses wake word via INMP441)
g_latest_tts_pcm = b""           # Latest TTS PCM buffer served losslessly over TCP /api/tts_pcm
g_tts_seq = 0                    # Monotonic TTS buffer ID (prevents race overwrites)
g_tts_buffers = collections.OrderedDict()  # id -> pcm_bytes (keeps last 4 replies)
g_tts_cache = collections.OrderedDict()    # normalized_text -> pcm_bytes (LRU cache, max 40)
g_voice_seq = 0
g_speaker_lock = threading.Lock()
g_speaker_queue = queue.Queue(maxsize=8)  # Single sequential speaker queue (prevents concurrent TTS overwrite)
g_prev_lamp_cmd = None           # Stores (pwr, br, cct, mode) before last change for "quay lại như cũ"
g_last_adjust_intent = ""        # Tracks "brighter" | "dimmer" | "warmer" | "cooler" for follow-up "thêm chút nữa"
g_pending_question = None        # {"question": str, "suggested_cmd": tuple|None, "expires_at": float}
g_proactive_dnd_until = 0.0      # Focus / Do-Not-Disturb timer suppressing proactive voice nudges
g_ollama_ready = False           # True once local Ollama model has been verified/warmed up
g_dialogue_memory = collections.deque(maxlen=6)  # Recent (user_cmd, assistant_reply) turns for AI context


def load_local_env_var(key: str, default: str = "") -> str:
    """Read config key from process environment or local project .env file (never logged/committed)."""
    val = os.environ.get(key, "").strip()
    if val:
        return val
    env_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    if k.strip() == key:
                        return v.strip().strip('"').strip("'")
        except Exception:
            pass
    return default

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


def get_os_subnet_broadcast_ip(lan_ip: str):
    """Compute the exact OS subnet broadcast (supports /23, /22, /24, etc.) from Windows ipconfig."""
    if not lan_ip or lan_ip == "127.0.0.1":
        return None
    if sys.platform == "win32":
        try:
            out = subprocess.check_output(["ipconfig"], text=True, errors="ignore", timeout=3.0)
            lines = out.splitlines()
            for idx, line in enumerate(lines):
                if lan_ip in line and "IPv4" in line:
                    for nxt in lines[idx + 1 : idx + 5]:
                        if "Subnet Mask" in nxt:
                            m = re.search(r"(\d+\.\d+\.\d+\.\d+)", nxt)
                            if m:
                                net = ipaddress.IPv4Interface(f"{lan_ip}/{m.group(1)}").network
                                return str(net.broadcast_address)
        except Exception:
            pass
    return None


def get_all_broadcast_targets(lan_ip: str):
    """Return deduplicated broadcast + mDNS unicast targets for reliable multi-NIC & non-/24 discovery."""
    targets = [BROADCAST_IP]
    os_bcast = get_os_subnet_broadcast_ip(lan_ip)
    if os_bcast and os_bcast not in targets:
        targets.append(os_bcast)
    slash24 = get_subnet_broadcast_ip(lan_ip)
    if slash24 and slash24 not in targets:
        targets.append(slash24)
    try:
        mdns_ip = socket.gethostbyname("smartlamp.local")
        if mdns_ip and mdns_ip not in targets:
            targets.append(mdns_ip)
    except Exception:
        pass
    return targets


def classify_posture(dist_cm: float) -> str:
    if dist_cm < 25.0:
        return "CÚI SÁT NGUY HIỂM (<25cm)"
    if dist_cm <= 65.0:
        return "Tư thế chuẩn (25-65cm)"
    if dist_cm <= 100.0:
        return "Ngồi xa (65-100cm)"
    return "Rời bàn (>100cm)"


DOMAIN_SCORE_KEYWORDS = [
    "hey shine", "shine ơi", "đèn ơi", "trợ lý ơi",
    "bật đèn", "tắt đèn", "mở đèn", "đèn bàn", "đèn ngủ",
    "học bài", "học tập", "đọc sách", "máy tính", "thư giãn", "ban đêm",
    "tăng sáng", "giảm sáng", "độ sáng", "sáng hơn", "tối hơn", "chói quá", "tối quá", "mỏi mắt",
    "vàng ấm", "trắng lạnh", "ánh sáng vàng", "ánh sáng trắng", "nhiệt màu",
    "nhiệt độ", "độ ẩm", "tư thế", "khoảng cách", "thời gian học", "phần trăm", "quay lại", "như cũ",
]

_SPOKEN_PERCENT_MAP = [
    (r"\bmột trăm\b", "100"),
    (r"\bchín mươi lăm\b", "95"),
    (r"\bchín mươi\b", "90"),
    (r"\btám mươi lăm\b", "85"),
    (r"\btám mươi\b", "80"),
    (r"\bbảy mươi lăm\b", "75"),
    (r"\bbảy mươi\b", "70"),
    (r"\bsáu mươi lăm\b", "65"),
    (r"\bsáu mươi\b", "60"),
    (r"\bnăm mươi lăm\b", "55"),
    (r"\bnăm mươi\b", "50"),
    (r"\bbốn mươi lăm\b", "45"),
    (r"\bbốn mươi\b", "40"),
    (r"\bba mươi lăm\b", "35"),
    (r"\bba mươi\b", "30"),
    (r"\bhai mươi lăm\b", "25"),
    (r"\bhai mươi\b", "20"),
    (r"\bmười lăm\b", "15"),
    (r"\bmười\b", "10"),
]


def disambiguate_vietnamese_homophones(raw_text: str) -> str:
    """
    Layer 0: Normalize Vietnamese phonetic/regional ASR confusions into clean smart-lamp domain text.
    Handles common Google STT homophones (bậc/bặt->bật, tắc/thắt->tắt, đè nơi->đèn ơi, hộc bài->học bài, etc.).
    """
    text = re.sub(r"\s+", " ", (raw_text or "").strip().lower())
    if not text:
        return ""

    # 1. Wake-word phonetic disambiguation
    text = re.sub(
        r"\b(đè\s+nơi|đen\s+ơi|đền\s+ơi|dèn\s+ơi|đèn\s+ới|đèn\s+ời|đèn\s+ơ|để\s+gói|để\s+nói|đem\s+ơi|đêm\s+ơi|tên\s+ơi|tiền\s+ơi|đầy\s+hơi|đàn\s+ơi|đàng\s+ơi|đan\s+ơi)\b",
        "đèn ơi",
        text,
    )
    # Standalone wake-word phonetic fix (e.g. user says just "Đèn ơi" and Google STT returns "nàng ơi" / "bình ơi" / "bé ơi")
    text = re.sub(
        r"^(?:nàng|bình|bé|bên|lên|đến|đề|dè|gà|đang)\s+(?:ơi|ới|ời)$",
        "đèn ơi",
        text,
    )
    # Context-aware wake-word fix when Google STT mishears "đèn ơi" before a lamp/context/sensor clause
    text = re.sub(
        r"^(?:nàng|bình|bé|bên|lên|tiền|đến|đề|dè|gà|bạn|đang)\s+(?:ơi|ới|ời)[,\s]+(?=(?:bật|mở|tắt|tăng|giảm|chỉnh|đặt|đổi|chuyển|kiểm\s+tra|đọc|xem|hỏi|cho|nhiệt|độ|ánh|khoảng|pin|chế\s+độ|tối|sáng|chói|mỏi|đau|mệt|ngủ|học|màu|tôi|anh|em|mình|phòng|đèn|quay|thêm|bớt|đừng|không|cắt|bắt))",
        "đèn ơi ",
        text,
    )
    text = re.sub(r"\b(hây|hay|hê|he|hai|hey)\s+(sai|sài|xay|xai|xài|shai|sine|size|side|shine)\b", "hey shine", text)
    text = re.sub(r"\b(xai|sai|sài|shai|xay)\s+(ơi|ới|ời)\b", "shine ơi", text)

    # 2. Power / action verb homophones
    text = re.sub(r"\b(bậc|bặt|bực|bặc|bật)\s+(đèn|sáng|lên|chế độ|cho|hộ|giùm|giúp)\b", r"bật \2", text)
    text = re.sub(r"\b(tắc|thắt|thắc|tặc|tác|tất|tắt)\s+(đèn|sáng|đi|hết|nguồn|cho|hộ|giùm|giúp|máy)\b", r"tắt \2", text)
    text = re.sub(r"\b(mỡ|mớ|mở)\s+(đèn|sáng|lên|chế độ)\b", r"mở \2", text)

    # 3. Preset, brightness, color & eye-comfort homophones
    text = re.sub(r"\b(hộc|hợp|hoạc|hóc|học)\s+(bài|tập)\b", r"học \2", text)
    text = re.sub(r"\bđọc\s+(sắc|xách|sát|sách)\b", "đọc sách", text)
    text = re.sub(r"\b(dàng|dàn|vằng|vàng)\s+(ấm|nắng|hơn|dịu|nhẹ)\b", r"vàng \2", text)
    text = re.sub(r"\b(trắn|trăng|trắng)\s+(lạnh|sán|xán|sáng|hơn|mát)\b", r"trắng \2", text)
    text = re.sub(r"\b(sán|xán|sáng)\s+(hơn|lên|thêm|quá|nhất|rồi)\b", r"sáng \2", text)
    text = re.sub(r"\b(tôi|thối|tồi|tối)\s+(quá|om|hơn|bớt|đi)\b", r"tối \2", text)
    text = re.sub(r"\b(chối|trói|chói)\s+(mắt|quá|lắm|ghê)\b", r"chói \2", text)
    text = re.sub(r"\b(mõi|mỗi|mỏi)\s+(mắt|quá)\b", r"mỏi \2", text)
    text = re.sub(r"\b(thư\s+giãng|thư\s+dãn|thứ\s+giãn)\b", "thư giãn", text)

    # 4. Sensor query homophones
    text = re.sub(r"\b(nhiệt\s+đọ|nhiệp\s+độ)\b", "nhiệt độ", text)
    text = re.sub(r"\b(đọ\s+ẩm|độ\s+ầm|độ\s+ấm)\b", "độ ẩm", text)
    text = re.sub(r"\b(tư\s+thê|tự\s+thế|tử\s+thế)\b", "tư thế", text)

    # 5. Spoken Vietnamese numbers -> digits (for brightness percentage like "năm mươi phần trăm" -> "50 phần trăm")
    for pat, digit in _SPOKEN_PERCENT_MAP:
        text = re.sub(pat + r"(?=\s*(%|phần trăm))", digit, text)

    return re.sub(r"\s+", " ", text).strip()


def select_best_vietnamese_transcript(raw_stt_result) -> str:
    """
    Layer 0b: Rank N-Best Google STT candidates using phonetic homophone cleanup + smart-lamp domain scoring.
    Accepts either `show_all=True` dict (`{"alternative": [...]}`) or plain string fallback.
    """
    if isinstance(raw_stt_result, str):
        return disambiguate_vietnamese_homophones(raw_stt_result)
    if not isinstance(raw_stt_result, dict):
        return ""

    alts = raw_stt_result.get("alternative") or []
    if not alts:
        return ""

    best_text = ""
    best_score = -1.0
    for idx, item in enumerate(alts):
        orig = (item.get("transcript") or "").strip()
        if not orig:
            continue
        cleaned = disambiguate_vietnamese_homophones(orig)
        conf = float(item.get("confidence", max(0.35, 0.85 - idx * 0.12)))
        score = conf

        # Reward smart-lamp domain relevance & wake-word matches
        for kw in DOMAIN_SCORE_KEYWORDS:
            if kw in cleaned:
                score += 0.45
        if any(w in cleaned for w in WAKE_WORDS):
            score += 0.60

        if score > best_score:
            best_score = score
            best_text = cleaned

    return best_text


def check_wake_word(text: str):
    """Wake-word detector with homophone normalization returning (has_wake, matched_word, remainder)."""
    low = disambiguate_vietnamese_homophones(text)
    for w in WAKE_WORDS:
        idx = low.find(w)
        if idx != -1:
            rem = re.sub(r"^[,\.\s\-\?\!:]+", "", low[idx + len(w) :]).strip()
            return True, w, rem
    return False, None, low


def highpass_filter_pcm(pcm_bytes: bytes, cutoff_hz: float = 110.0) -> bytes:
    """Apply a fast 1st-order high-pass filter to strip low-frequency room rumble/hum (<110Hz)."""
    n_samples = len(pcm_bytes) // 2
    if n_samples < 4:
        return pcm_bytes
    rc = 1.0 / (2.0 * math.pi * cutoff_hz)
    dt = 1.0 / float(AUDIO_SAMPLE_RATE)
    alpha = rc / (rc + dt)

    if HAS_NUMPY:
        arr = np.frombuffer(pcm_bytes[: n_samples * 2], dtype=np.int16).astype(np.float32)
        out = np.empty_like(arr)
        prev_x = float(arr[0])
        prev_y = 0.0
        out[0] = 0.0
        for i in range(1, n_samples):
            x = float(arr[i])
            y = alpha * (prev_y + x - prev_x)
            out[i] = y
            prev_x = x
            prev_y = y
        return np.clip(np.round(out), -32768, 32767).astype(np.int16).tobytes()

    samples = struct.unpack(f"<{n_samples}h", pcm_bytes[: n_samples * 2])
    out_list = [0]
    prev_x = float(samples[0])
    prev_y = 0.0
    for i in range(1, n_samples):
        x = float(samples[i])
        y = alpha * (prev_y + x - prev_x)
        out_list.append(max(-32768, min(32767, int(y))))
        prev_x = x
        prev_y = y
    return struct.pack(f"<{n_samples}h", *out_list)


def compute_pcm_metrics(pcm_bytes: bytes):
    """Compute peak amplitude, RMS energy, and silent-flat-gated visualizer arrays from 16kHz 16-bit mono PCM."""
    n_samples = len(pcm_bytes) // 2
    if n_samples == 0:
        return 0, 0.0, [0.0] * 64, [0.0] * 32

    if HAS_NUMPY:
        arr = np.frombuffer(pcm_bytes[: n_samples * 2], dtype=np.int16).astype(np.float32)
        arr = arr - float(np.mean(arr))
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


def normalize_pcm_for_stt(pcm_bytes: bytes, target_peak: int = 22000, max_gain: float = 14.0) -> bytes:
    """High-pass filter, consonant pre-emphasis & normalize INMP441 speech cleanly for Vietnamese STT."""
    n_samples = len(pcm_bytes) // 2
    if n_samples == 0:
        return pcm_bytes
    cleaned_bytes = highpass_filter_pcm(pcm_bytes, cutoff_hz=110.0)
    if HAS_NUMPY:
        arr = np.frombuffer(cleaned_bytes[: n_samples * 2], dtype=np.int16).astype(np.float32)
        # Gentle consonant pre-emphasis (boosts 2-4kHz clarity of 'đ', 't', 'b', 'ch' after MCU FIR LPF)
        if n_samples > 2:
            arr[1:] = arr[1:] - 0.35 * arr[:-1]
        p995 = float(np.percentile(np.abs(arr), 99.5))
        peak = max(p995, 10.0)
        if float(np.max(np.abs(arr))) < 10.0:
            return cleaned_bytes
        gain = min(max_gain, target_peak / peak)
        out = np.clip(np.round(arr * gain), -32768, 32767).astype(np.int16)
        return out.tobytes()

    samples = struct.unpack(f"<{n_samples}h", cleaned_bytes[: n_samples * 2])
    peak = max(abs(s) for s in samples)
    if peak < 10:
        return cleaned_bytes
    gain = min(max_gain, target_peak / float(peak))
    scaled = [max(-32768, min(32767, int(s * gain))) for s in samples]
    return struct.pack(f"<{n_samples}h", *scaled)


def normalize_text_for_tts(text: str) -> str:
    """Normalize technical units and strip markdown/emojis so Vietnamese TTS reads naturally."""
    s = (text or "").strip()
    if not s:
        return ""
    # Strip markdown formatting & emojis/non-speech symbols
    s = re.sub(r"[*_`#~]+", " ", s)
    s = re.sub(r"\b(\d{3,4})\s*[kK]\b", r"\1 kelvin", s)
    s = re.sub(r"°\s*[cC]\b", " độ C", s)
    s = re.sub(r"(\d+)\s*%", r"\1 phần trăm", s)
    s = re.sub(r"\bUSB[\s\-]?C\b", "U S B C", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d+(?:[.,]\d+)?)\s*cm\b", r"\1 centimet", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _split_tts_chunks(text: str, max_len: int = 180):
    """Split long TTS text along sentence/clause/word boundaries (never mid-word)."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    if not s:
        return []
    if len(s) <= max_len:
        return [s]

    chunks = []
    # First split by sentence punctuation while keeping punctuation attached
    sentences = [p.strip() for p in re.split(r"(?<=[\.\!\?\;\:])\s+", s) if p.strip()]
    current = ""
    for sent in sentences:
        if len(sent) <= max_len:
            if not current:
                current = sent
            elif len(current) + 1 + len(sent) <= max_len:
                current = f"{current} {sent}"
            else:
                chunks.append(current)
                current = sent
        else:
            if current:
                chunks.append(current)
                current = ""
            # Split long sentence along commas or word spaces
            words = sent.split(" ")
            buf = ""
            for w in words:
                if not buf:
                    buf = w
                elif len(buf) + 1 + len(w) <= max_len:
                    buf = f"{buf} {w}"
                else:
                    chunks.append(buf)
                    buf = w
            if buf:
                current = buf
    if current:
        chunks.append(current)
    return chunks


def _scale_and_fade_pcm_pure_python(raw_bytes: bytes, target_ratio: float = 0.28) -> bytes:
    """Safe pure-Python silence-trim, attenuation (0.28) & fade-in/out when numpy is absent."""
    n = len(raw_bytes) // 2
    if n < 4:
        return raw_bytes
    samples = list(struct.unpack(f"<{n}h", raw_bytes[: n * 2]))
    first_nz = 0
    last_nz = n - 1
    for i, v in enumerate(samples):
        if abs(v) > 250:
            first_nz = max(0, i - 480)
            break
    for i in range(n - 1, -1, -1):
        if abs(samples[i]) > 250:
            last_nz = min(n - 1, i + 480)
            break
    if last_nz > first_nz:
        samples = samples[first_nz : last_nz + 1]
    peak = max((abs(v) for v in samples), default=1)
    scale = min(1.0, (32767.0 * target_ratio) / max(float(peak), 1.0))
    m = len(samples)
    fade_len = min(192, m // 4)
    out = []
    for i, v in enumerate(samples):
        val = v * scale
        if fade_len > 1:
            if i < fade_len:
                val *= i / float(fade_len - 1)
            elif i >= m - fade_len:
                val *= (m - 1 - i) / float(fade_len - 1)
        out.append(max(-32768, min(32767, int(round(val)))))
    return struct.pack(f"<{m}h", *out)


def synthesize_vietnamese_pcm(text: str) -> bytes:
    """
    Synthesize Vietnamese speech into 16kHz 16-bit mono PCM (attenuated 0.28 + fade-in/out).
    Uses Speech Normalizer + LRU RAM Cache (<150ms for repeated phrases) + Edge Neural TTS
    with word-safe Google Vietnamese TTS fallback.
    """
    clean_text = normalize_text_for_tts(text)
    if not clean_text or not HAS_MINIAUDIO:
        return b""

    with g_lock:
        cached = g_tts_cache.get(clean_text)
        if cached:
            g_tts_cache.move_to_end(clean_text)
            return cached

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

            mp3_bytes = asyncio.run(asyncio.wait_for(_fetch_edge(), timeout=2.5))
        except Exception:
            mp3_bytes = b""

    # Backend 2: Google Translate Vietnamese TTS (word/punctuation-safe chunking)
    if len(mp3_bytes) < 400:
        try:
            chunks = _split_tts_chunks(clean_text, max_len=180)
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
            pcm_out = np.clip(np.round(clean), -32768, 32767).astype(np.int16).tobytes()
        else:
            pcm_out = _scale_and_fade_pcm_pure_python(bytes(decoded.samples), target_ratio=0.28)

        if pcm_out:
            with g_lock:
                g_tts_cache[clean_text] = pcm_out
                g_tts_cache.move_to_end(clean_text)
                while len(g_tts_cache) > 40:
                    g_tts_cache.popitem(last=False)
        return pcm_out
    except Exception as e:
        print(f"[TTS] Audio decode error: {e}")
        return b""


def _validate_ai_lamp_cmd(raw_cmd):
    """Safely validate and clamp AI-returned [pwr, br, cct, mode] so ESP32 never gets invalid values."""
    if not isinstance(raw_cmd, (list, tuple)) or len(raw_cmd) != 4:
        return None
    try:
        pwr = 1 if int(raw_cmd[0]) != 0 else 0
        br = max(0, min(100, int(raw_cmd[1])))
        if pwr == 1 and br == 0:
            br = 50
        if pwr == 0:
            br = 0
        cct = max(2700, min(6500, int(raw_cmd[2])))
        md = max(0, min(5, int(raw_cmd[3])))
        return (pwr, br, cct, md)
    except Exception:
        return None


def _extract_json_object(raw_text: str):
    """Extract JSON dict cleanly even if LLM wraps response in markdown fences."""
    if not raw_text:
        return None
    s = raw_text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{.*\}", s, re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                pass
    return None


def _parse_ai_context_response(parsed: dict, backend_label: str, intent_prefix: str):
    """Normalize structured AI JSON into {lamp_cmd, action, reply, intent_tag, ignore, expect_followup, suggested_cmd}."""
    if not isinstance(parsed, dict):
        return None
    intent = str(parsed.get("intent") or "").strip().lower()
    if intent == "ignore":
        return {
            "lamp_cmd": None,
            "action": str(parsed.get("action") or f"{backend_label} — Bỏ qua nhiễu/câu vô nghĩa")[:80],
            "reply": "",
            "intent_tag": f"{intent_prefix}_ignore",
            "ignore": True,
            "expect_followup": False,
            "suggested_cmd": None,
        }
    reply = str(parsed.get("reply") or "").strip()
    lamp_cmd = _validate_ai_lamp_cmd(parsed.get("lamp_cmd"))
    suggested_cmd = _validate_ai_lamp_cmd(parsed.get("suggested_cmd"))
    expect_followup = bool(parsed.get("expect_followup", False)) or ("?" in reply)
    if not reply and lamp_cmd is None:
        return None
    return {
        "lamp_cmd": lamp_cmd,
        "action": str(parsed.get("action") or backend_label)[:80],
        "reply": (reply or "Đã cập nhật trạng thái đèn theo ngữ cảnh.")[:240],
        "intent_tag": f"{intent_prefix}_{intent or 'ctx'}",
        "ignore": False,
        "expect_followup": expect_followup,
        "suggested_cmd": suggested_cmd,
    }


def is_meaningless_transcript(text: str) -> bool:
    """Detect short/garbled noise transcripts with zero lamp, sensor, or conversational intent."""
    cleaned = re.sub(r"[^\w\sàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", " ", (text or "").lower())
    words = [w for w in cleaned.split() if w]
    if not words:
        return True
    # Pure filler / single-char / noise bursts
    filler = {"à", "ừ", "ờ", "ơ", "uh", "um", "a", "e", "i", "o", "u", "dạ", "vâng", "hả", "gì"}
    if all(w in filler or len(w) == 1 for w in words):
        return True
    # Domain or question indicators -> NOT meaningless
    meaningful_hints = (
        "đèn", "sáng", "tối", "bật", "tắt", "mở", "chế độ", "học", "đọc", "ngủ", "mắt",
        "vàng", "trắng", "ấm", "lạnh", "nhiệt", "ẩm", "pin", "tư thế", "khoảng cách", "giờ",
        "chào", "cảm ơn", "tạm biệt", "giúp", "mấy", "bao nhiêu", "tại sao", "như thế nào",
        "mệt", "lưng", "chữ", "nhìn", "quay lại", "thêm", "bớt", "nữa", "đừng", "không",
        "tập trung", "làm phiền", "nhắc", "nên", "tư vấn", "gợi ý",
    )
    joined = " ".join(words)
    if any(h in joined for h in meaningful_hints):
        return False
    # Short 1-2 word non-domain utterances are almost always room noise / STT mishearings
    return len(words) <= 2


def warmup_ollama_model():
    """Pre-load local Ollama qwen2.5:3b into GPU VRAM at server startup so first voice query is instant."""
    global g_ollama_ready
    if not HAS_REQUESTS:
        return
    ollama_url = load_local_env_var("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model = load_local_env_var("OLLAMA_MODEL", "qwen2.5:3b")
    keep_alive = load_local_env_var("OLLAMA_KEEP_ALIVE", "30m")
    payload = {
        "model": ollama_model,
        "messages": [{"role": "user", "content": "OK"}],
        "stream": False,
        "keep_alive": keep_alive,
        "options": {"num_predict": 4, "num_ctx": 2048, "use_mmap": True},
    }
    last_err = None
    for attempt in range(2):
        try:
            r = requests.post(f"{ollama_url}/api/chat", json=payload, timeout=30.0)
            if r.status_code == 200:
                g_ollama_ready = True
                print(f"[AI] Ollama Local-First READY & warmed in VRAM: {ollama_model} (num_ctx=2048, keep_alive={keep_alive})")
                return
            last_err = f"HTTP {r.status_code}"
        except Exception as e:
            last_err = e
        if attempt == 0:
            time.sleep(2.0)
    print(f"[AI] Ollama Local offline/not ready ({ollama_model}): {last_err}")


def call_ai_llm_with_context(command_text: str, telemetry: dict, dialogue_history=None, pending_question=None):
    """
    Layer 2: Structured AI LLM Context Analyzer & Conversational Companion (Ollama Local-First, Gemini optional fallback).
    Runs 100% on PC Server (0 load on ESP32). Uses XML-structured prompt + few-shot examples + JSON schema.
    """
    if not HAS_REQUESTS:
        return None

    hist_lines = []
    for u_txt, a_txt in list(dialogue_history or [])[-4:]:
        hist_lines.append(f"- Người dùng: {u_txt} | Trợ lý: {a_txt}")
    hist_block = "\n".join(hist_lines) if hist_lines else "(Chưa có lịch sử trước đó)"

    pending_block = "(Không có câu hỏi đang chờ xác nhận)"
    if isinstance(pending_question, dict) and pending_question.get("question"):
        pending_block = (
            f"Đèn vừa hỏi: \"{pending_question.get('question')}\" | "
            f"Lệnh đề xuất nếu đồng ý: {pending_question.get('suggested_cmd')}"
        )

    system_prompt = (
        "<persona>\n"
        "Bạn là trợ lý đèn bàn thông minh thân thiện, đồng hành cùng người dùng khi học tập và làm việc. "
        "Luôn trả lời bằng văn nói tiếng Việt tự nhiên, ấm áp, ngắn gọn tối đa 2 câu (dưới 28 từ), "
        "không dùng emoji, không dùng ký hiệu markdown.\n"
        "</persona>\n"
        "<telemetry>\n"
        f"power={int(bool(telemetry.get('lamp_power', telemetry.get('brightness', 0) > 0)))}, "
        f"brightness={int(telemetry.get('brightness', 0))}%, cct={int(telemetry.get('cct', 4000))}K, "
        f"mode={int(telemetry.get('mode', 0))} (0=Học Tập 80%/5000K, 1=Đọc Sách 70%/4000K, 2=Máy Tính 40%/4000K, "
        f"3=Thư Giãn 35%/3000K, 4=Ban Đêm 10%/2700K, 5=Thủ Công), "
        f"temp={float(telemetry.get('temperature', 0.0)):.1f}C, hum={float(telemetry.get('humidity', 0.0)):.0f}%, "
        f"lux={float(telemetry.get('lux', 0.0)):.0f}, dist={float(telemetry.get('distance_cm', 0.0)):.0f}cm, "
        f"study_min={int(telemetry.get('session_sec', 0)) // 60}, battery={int(telemetry.get('battery_soc', 100))}%.\n"
        "</telemetry>\n"
        f"<pending_question>\n{pending_block}\n</pending_question>\n"
        f"<history>\n{hist_block}\n</history>\n"
        "<rules>\n"
        "1. intent='ignore': Câu nhiễu STT vô nghĩa, lầm bầm, nói chuyện ngoài lề không liên quan đèn/học tập/trợ lý -> lamp_cmd=null, reply='', expect_followup=false.\n"
        "2. intent='command': Lệnh điều khiển đèn (kể cả sửa lỗi đồng âm STT theo trạng thái đèn hoặc ngữ cảnh sinh hoạt như 'không thấy chữ', 'mỏi mắt', 'đi ngủ', hoặc đồng ý với pending_question) -> trả lamp_cmd=[pwr, br, cct, mode] hợp lệ.\n"
        "3. intent='reply': Câu hỏi tư vấn ánh sáng/học tập, trò chuyện, câu phủ định ('đừng tắt đèn') -> lamp_cmd=null, trả lời ngắn gọn; nếu muốn gợi ý bật chế độ nào thì đặt suggested_cmd=[pwr, br, cct, mode] và expect_followup=true kèm câu hỏi ngắn.\n"
        "4. Trả về DUY NHẤT 1 JSON hợp lệ đúng khóa: "
        '{"intent":"command"|"reply"|"ignore","lamp_cmd":[pwr,br,cct,mode]|null,"suggested_cmd":[pwr,br,cct,mode]|null,"expect_followup":true|false,"action":"mô tả <=60 ký tự","reply":"câu nói tiếng Việt <=28 từ"}\n'
        "</rules>\n"
        "<examples>\n"
        'User: "đọc sách buổi tối nên để đèn thế nào" -> {"intent":"reply","lamp_cmd":null,"suggested_cmd":[1,70,4000,1],"expect_followup":true,"action":"Tư vấn ánh sáng đọc sách","reply":"Đọc sách buổi tối nên để khoảng 70 phần trăm ánh sáng trung tính 4000 kelvin cho dịu mắt. Bạn muốn tôi bật chế độ Đọc Sách luôn không?"}\n'
        'User: "đèn đang bật, cắt đèn hộ mình" -> {"intent":"command","lamp_cmd":[0,0,4000,0],"suggested_cmd":null,"expect_followup":false,"action":"Sửa STT -> Tắt đèn","reply":"Đã tắt đèn bàn cho bạn rồi nhé."}\n'
        'User: "hôm nay học mệt quá" -> {"intent":"reply","lamp_cmd":null,"suggested_cmd":[1,35,3000,3],"expect_followup":true,"action":"Đồng hành & gợi ý thư giãn","reply":"Bạn cố gắng nhiều rồi, nên nghỉ mắt vài phút nhé. Tôi chuyển sang ánh sáng vàng thư giãn giúp bạn không?"}\n'
        'User: "bình gói ờ à" -> {"intent":"ignore","lamp_cmd":null,"suggested_cmd":null,"expect_followup":false,"action":"Bỏ qua nhiễu STT","reply":""}\n'
        "</examples>"
    )

    user_msg = f"<user_input>{command_text}</user_input>"

    # Backend 1 (PRIMARY): Local Ollama SLM on RTX 3060 (0 token cost, private, fast with keep_alive)
    ollama_url = load_local_env_var("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model = load_local_env_var("OLLAMA_MODEL", "qwen2.5:3b")
    keep_alive = load_local_env_var("OLLAMA_KEEP_ALIVE", "30m")
    try:
        r = requests.post(
            f"{ollama_url}/api/chat",
            json={
                "model": ollama_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_msg},
                ],
                "format": "json",
                "stream": False,
                "keep_alive": keep_alive,
                "options": {"temperature": 0.2, "num_predict": 180, "num_ctx": 2048, "use_mmap": True},
            },
            timeout=10.0,
        )
        if r.status_code == 200:
            msg_obj = r.json().get("message") or {}
            raw_out = (msg_obj.get("content") or r.json().get("response") or "").strip()
            parsed = _extract_json_object(raw_out)
            res = _parse_ai_context_response(parsed, f"Ollama Local ({ollama_model})", "ai_ollama")
            if res:
                return res
            if raw_out:
                return {
                    "lamp_cmd": None,
                    "action": f"Ollama Local ({ollama_model})",
                    "reply": raw_out[:210],
                    "intent_tag": "ai_ollama",
                    "ignore": False,
                    "expect_followup": "?" in raw_out,
                    "suggested_cmd": None,
                }
    except Exception:
        pass

    # Backend 2 (OPTIONAL FALLBACK): Google Gemini API if GEMINI_API_KEY is configured in .env
    gemini_key = load_local_env_var("GEMINI_API_KEY")
    if gemini_key:
        model_name = load_local_env_var("GEMINI_MODEL", "gemini-2.5-flash")
        for m_try in [model_name, "gemini-2.0-flash"]:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_try}:generateContent?key={gemini_key}"
                payload = {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                    "generationConfig": {
                        "temperature": 0.2,
                        "maxOutputTokens": 220,
                        "responseMimeType": "application/json",
                    },
                }
                r = requests.post(url, json=payload, timeout=5.0)
                if r.status_code == 200:
                    cands = r.json().get("candidates") or []
                    if cands:
                        parts = (cands[0].get("content") or {}).get("parts") or []
                        raw_out = "".join(p.get("text", "") for p in parts).strip()
                        parsed = _extract_json_object(raw_out)
                        res = _parse_ai_context_response(parsed, f"AI Gemini ({m_try})", "ai_gemini")
                        if res:
                            return res
            except Exception:
                continue

    return None


def _has_negation_for(cmd: str, verb_pattern: str) -> bool:
    """Detect Vietnamese negation right before an action verb (e.g. 'đừng tắt đèn', 'không cần bật đèn')."""
    neg_pat = r"(?:đừng|đừng có|không|không cần|không muốn|khỏi|chưa cần|chưa muốn)\s+(?:\w+\s+){0,2}(?:" + verb_pattern + r")"
    return re.search(neg_pat, cmd) is not None


def _is_self_correction_or_conflicting(cmd: str) -> bool:
    """Detect explicit self-correction connectors or directly conflicting intents in one utterance."""
    if re.search(r"\b(?:à\s+thôi|mà\s+thôi|thôi\s+đổi\s+lại|nhầm|khoan\s+đã|hay\s+là|nhưng\s+mà|ý\s+là|đổi\s+lại)\b", cmd):
        return True
    has_on = re.search(r"\b(?:bật|mở)\s+đèn\b", cmd) is not None
    has_off = re.search(r"\btắt\s+đèn\b", cmd) is not None
    has_up = re.search(r"\b(?:tăng\s+sáng|tăng\s+độ\s+sáng|sáng\s+hơn|tối\s+quá|hơi\s+tối)\b", cmd) is not None
    has_down = re.search(r"\b(?:giảm\s+sáng|giảm\s+độ\s+sáng|tối\s+hơn|chói\s+mắt|chói\s+quá)\b", cmd) is not None
    if (has_on and has_off) or (has_up and has_down):
        return True
    if "," in cmd and len([p for p in cmd.split(",") if p.strip()]) >= 3:
        return True
    return False


def _split_multi_clauses(cmd: str):
    """Split self-correcting or multi-command Vietnamese utterances into ordered clauses."""
    sep_pat = (
        r"[,;]+|"
        r"\b(?:à\s+thôi|mà\s+thôi|thôi\s+đổi\s+lại|thôi|nhầm|khoan\s+đã|hay\s+là|nhưng\s+mà|nhưng|ý\s+là|đổi\s+lại|sau\s+đó|xong\s+rồi|rồi|và)\b"
    )
    raw_parts = [p.strip() for p in re.split(sep_pat, cmd) if p and p.strip()]

    # If Google STT omitted commas in a long run-on chain, also split before repeated command starters
    if len(raw_parts) <= 1 and len(cmd.split()) >= 7:
        starter_pat = (
            r"(?=\b(?:bật\s+đèn|mở\s+đèn|tắt\s+đèn|chuyển\s+sang|tăng\s+độ\s+sáng|giảm\s+độ\s+sáng|"
            r"tăng\s+sáng|giảm\s+sáng|tôi\s+thấy|phòng\s+tôi|tôi\s+sắp|chuẩn\s+bị\s+đi\s+ngủ)\b)"
        )
        runon = [p.strip() for p in re.split(starter_pat, cmd) if p and p.strip()]
        if len(runon) >= 2:
            raw_parts = runon

    return raw_parts


def _needs_multi_clause_resolution(cmd: str) -> bool:
    """Backward-compatible helper: True if utterance contains self-correction, conflict, or sequential chain."""
    if _is_self_correction_or_conflicting(cmd):
        return True
    if re.search(r"\b(?:sau\s+đó|xong\s+rồi)\b", cmd):
        return True
    # Comma-separated clause where one clause has negation (e.g. "đừng tắt đèn, tăng độ sáng 20%")
    if ("," in cmd or ";" in cmd) and _has_negation_for(cmd, r"tắt|ngắt|bật|mở|giảm|tăng|chỉnh|đổi"):
        return True
    return False


def _is_advisory_or_question(cmd: str) -> bool:
    """Detect advisory/conversational questions (not direct sensor queries) that should route to Ollama Local AI."""
    # Direct sensor telemetry queries stay in Fast Path (~1ms)
    direct_sensor = (
        "nhiệt độ", "độ ẩm", "bao nhiêu độ", "nóng không", "thời tiết phòng",
        "ánh sáng phòng", "ánh sáng hiện tại", "cường độ ánh sáng", "độ sáng phòng", "bao nhiêu lux",
        "tư thế", "khoảng cách", "học được bao lâu", "ngồi bao lâu", "thời gian học", "mấy phút rồi",
        "pin", "sạc chưa", "nguồn điện", "mấy giờ", "thời gian hiện tại",
    )
    if any(k in cmd for k in direct_sensor):
        return False
    advisory_markers = (
        r"\bnên\b", r"\btại\s+sao\b", r"\bvì\s+sao\b", r"\bthế\s+nào\b", r"\bra\s+sao\b",
        r"\btư\s+vấn\b", r"\bgợi\s+ý\b", r"\bgiải\s+thích\b", r"\bcó\s+tốt\s+không\b",
        r"\bcó\s+hại\s+không\b", r"\bmấy\s+phần\s+trăm\b", r"\bbao\s+nhiêu\s+(?:phần\s+trăm|k|kelvin)\b",
        r"\bnhư\s+thế\s+nào\b", r"\blàm\s+sao\b",
    )
    return any(re.search(p, cmd) for p in advisory_markers)


def _match_standalone_word(cmd: str, word: str, exclude_phrases=()) -> bool:
    """Word-boundary matcher that avoids false positives like 'nổi bật' or 'viết tắt'."""
    cleaned = cmd
    for ex in exclude_phrases:
        cleaned = re.sub(r"\b" + re.escape(ex) + r"\b", " ", cleaned)
    return re.search(r"\b" + re.escape(word) + r"\b", cleaned) is not None


def interpret_vietnamese_command(
    command_text: str,
    telemetry: dict,
    context: dict = None,
    allow_llm: bool = True,
    _is_subclause: bool = False,
):
    """
    Hybrid 2-Tier Local-First Vietnamese Smart-Lamp Command & Interactive Companion Interpreter:
      Layer 0: Homophone disambiguation, spoken-number normalization, pending-question confirmation,
               self-correction resolver & sequential multi-clause State Coalescing
      Layer 1: Fast Path (~1ms) with Local Negation Guard, Undo Memory, Focus DND, Relative/Absolute %,
               Explicit Kelvin, Situational Eye-Care, Follow-up Context & Live Sensor Queries
      Layer 2: Ollama Local-First (qwen2.5:3b on RTX 3060) -> optional Gemini API -> Built-in Filter
    Returns dict: {"lamp_cmd": (pwr, br, cct, mode) or None, "action": str, "reply": str, ...}
    """
    cmd = disambiguate_vietnamese_homophones(command_text)
    ctx = context or {}

    # 0a. Polite Conversation Closer (closes follow-up listening cleanly)
    if not _is_subclause and re.fullmatch(
        r"(?:cảm\s+ơn(?:\s+(?:bạn|nhé|nhiều|đèn))?|thôi\s+được\s+rồi|được\s+rồi|ok\s+rồi|ổn\s+rồi|tạm\s+biệt|không\s+có\s+gì)",
        cmd,
    ):
        return {
            "lamp_cmd": None,
            "action": "Kết thúc lượt hội thoại lịch sự",
            "reply": "Không có gì, cần gì bạn cứ gọi tôi nhé.",
            "intent_tag": "close_chat",
            "expect_followup": False,
        }

    # 0b. Pending Question Confirmation ("ừ / có / bật đi" or "không / thôi" right after lamp asked a question)
    pending_q = ctx.get("pending_question")
    if not _is_subclause and isinstance(pending_q, dict) and pending_q.get("suggested_cmd"):
        if re.search(r"^(?:ừ|ừm|có|được|ok|okay|vâng|dạ|đồng\s+ý|bật\s+đi|chuyển\s+đi|làm\s+đi|nhờ\s+bạn|được\s+đấy|có\s+nhé)(?:\s+.*)?$", cmd) and len(cmd.split()) <= 5:
            s_cmd = _validate_ai_lamp_cmd(pending_q.get("suggested_cmd"))
            if s_cmd:
                pwr, br, cct, md = s_cmd
                mode_names = ["Học Tập", "Đọc Sách", "Máy Tính", "Thư Giãn", "Ban Đêm", "Thủ Công"]
                m_name = mode_names[md] if 0 <= md < len(mode_names) else "Thủ Công"
                reply = (
                    f"Đã chuyển sang chế độ {m_name} mức {br} phần trăm cho bạn rồi nhé."
                    if pwr else "Đã tắt đèn bàn cho bạn rồi nhé."
                )
                return {
                    "lamp_cmd": s_cmd,
                    "action": f"Xác nhận gợi ý -> {m_name} ({br}%, {cct}K)",
                    "reply": reply,
                    "intent_tag": "confirm_pending",
                    "clear_pending": True,
                    "expect_followup": False,
                }
        if re.search(r"^(?:không|thôi|khỏi|không\s+cần|chưa\s+cần|để\s+sau|thôi\s+khỏi)(?:\s+.*)?$", cmd) and len(cmd.split()) <= 4:
            return {
                "lamp_cmd": None,
                "action": "Từ chối gợi ý chủ động",
                "reply": "Vâng, tôi giữ nguyên trạng thái hiện tại nhé.",
                "intent_tag": "decline_pending",
                "clear_pending": True,
                "expect_followup": False,
            }

    # 0c. Focus / Do-Not-Disturb Mode for Proactive Companion
    if not _is_subclause and any(k in cmd for k in ["đừng làm phiền", "tắt nhắc nhở", "chế độ tập trung", "tập trung học đừng nhắc"]):
        return {
            "lamp_cmd": None,
            "action": "Bật chế độ Tập Trung (tắt nhắc chủ động 45 phút)",
            "reply": "Đã bật chế độ không làm phiền trong 45 phút, bạn yên tâm tập trung học nhé.",
            "intent_tag": "focus_dnd_on",
            "dnd_minutes": 45,
            "expect_followup": False,
        }
    if not _is_subclause and any(k in cmd for k in ["bật nhắc nhở", "tắt chế độ tập trung", "nhắc lại cho tôi"]):
        return {
            "lamp_cmd": None,
            "action": "Bật lại nhắc nhở chủ động",
            "reply": "Đã bật lại chế độ nhắc nhở tư thế và nghỉ mắt cho bạn.",
            "intent_tag": "focus_dnd_off",
            "dnd_minutes": 0,
            "expect_followup": False,
        }

    # 0d. Advisory / Conversational Question Gate -> Route to Ollama Local-First AI BEFORE Layer 1 presets!
    if not _is_subclause and _is_advisory_or_question(cmd):
        if allow_llm:
            ai_res = call_ai_llm_with_context(command_text, telemetry, ctx.get("dialogue_history"), pending_q)
            if ai_res:
                return ai_res
        # Graceful built-in advisory fallback when Ollama is offline
        if "đọc sách" in cmd:
            return {
                "lamp_cmd": None,
                "action": "Tư vấn ánh sáng đọc sách (Offline)",
                "reply": "Đọc sách nên để khoảng 70 phần trăm ánh sáng trung tính 4000 kelvin cho dịu mắt. Bạn có muốn tôi bật chế độ Đọc Sách không?",
                "intent_tag": "advisory_offline",
                "expect_followup": True,
                "suggested_cmd": (1, 70, 4000, 1),
            }
        if any(k in cmd for k in ["học bài", "học tập", "ôn thi"]):
            return {
                "lamp_cmd": None,
                "action": "Tư vấn ánh sáng học tập (Offline)",
                "reply": "Học bài nên để 80 phần trăm ánh sáng trắng 5000 kelvin để tỉnh táo. Bạn muốn tôi bật chế độ Học Tập luôn không?",
                "intent_tag": "advisory_offline",
                "expect_followup": True,
                "suggested_cmd": (1, 80, 5000, 0),
            }
        return {
            "lamp_cmd": None,
            "action": "Tư vấn ánh sáng chung (Offline)",
            "reply": "Bạn nên giữ khoảng cách 35 đến 50 centimet và nghỉ mắt 5 phút sau mỗi 45 phút học nhé.",
            "intent_tag": "advisory_offline",
            "expect_followup": False,
        }

    # 0e. Multi-Clause Resolver:
    #     - Self-correction / Conflicting intents -> prefer final valid clause ("Chốt ý cuối")
    #     - Sequential / Additive clauses (including local negation in 1 clause + valid command in another)
    #       -> State Coalescing Engine merges all valid clauses into 1 atomic lamp_cmd!
    if not _is_subclause and _needs_multi_clause_resolution(cmd):
        clauses = _split_multi_clauses(cmd)
        if len(clauses) >= 2:
            if _is_self_correction_or_conflicting(cmd):
                for clause in reversed(clauses):
                    sub = interpret_vietnamese_command(
                        clause, telemetry, context=ctx, allow_llm=False, _is_subclause=True
                    )
                    if not sub.get("ignore") and sub.get("intent_tag") not in ("unknown", "local_ignore"):
                        sub["action"] = f"Chốt ý cuối: {sub['action']}"[:80]
                        return sub
            else:
                # Sequential State Coalescing: apply each valid non-negated clause onto draft telemetry
                draft_tel = dict(telemetry)
                final_cmd = None
                applied_actions = []
                applied_replies = []
                last_tag = "coalesced"
                for clause in clauses:
                    sub = interpret_vietnamese_command(
                        clause, draft_tel, context=ctx, allow_llm=False, _is_subclause=True
                    )
                    tag = sub.get("intent_tag", "")
                    if sub.get("ignore") or tag in ("unknown", "local_ignore", "negation"):
                        continue
                    if sub.get("lamp_cmd") is not None:
                        final_cmd = sub["lamp_cmd"]
                        pwr, br, cct, md = final_cmd
                        draft_tel["lamp_power"] = pwr
                        draft_tel["brightness"] = br
                        draft_tel["cct"] = cct
                        draft_tel["mode"] = md
                        last_tag = tag
                    if sub.get("action"):
                        applied_actions.append(sub["action"])
                    if sub.get("reply"):
                        applied_replies.append(sub["reply"].rstrip("."))
                if final_cmd is not None or applied_replies:
                    unified_reply = ". ".join(applied_replies[:2]) + "." if applied_replies else "Đã cập nhật đèn theo yêu cầu."
                    return {
                        "lamp_cmd": final_cmd,
                        "action": ("Gộp lệnh: " + " + ".join(applied_actions))[:80],
                        "reply": unified_reply[:220],
                        "intent_tag": last_tag,
                        "expect_followup": last_tag in ("brighter", "dimmer", "warmer", "cooler"),
                    }

    curr_pwr = 1 if (telemetry.get("lamp_power", telemetry.get("brightness", 0) > 0)) else 0
    curr_br = int(telemetry.get("brightness", 80) or 0)
    curr_cct = int(telemetry.get("cct", 4000) or 4000)
    curr_mode = int(telemetry.get("mode", 0) or 0)
    prev_cmd = ctx.get("prev_lamp_cmd")
    last_intent = ctx.get("last_intent", "")

    # 1. Undo / Previous State Memory ("quay lại chế độ cũ", "như cũ", "hoàn tác")
    if any(k in cmd for k in ["chế độ cũ", "quay lại như cũ", "quay lại", "như cũ", "hoàn tác", "như ban nãy", "như nãy"]):
        if prev_cmd and len(prev_cmd) == 4:
            p_pwr, p_br, p_cct, p_md = prev_cmd
            state_desc = f"mức sáng {p_br}%, nhiệt màu {p_cct}K" if p_pwr else "tắt đèn"
            return {
                "lamp_cmd": (p_pwr, p_br, p_cct, p_md),
                "action": f"Khôi phục trạng thái cũ ({state_desc})",
                "reply": f"Đã khôi phục lại trạng thái trước đó của đèn với {state_desc}.",
                "intent_tag": "undo",
            }
        return {
            "lamp_cmd": None,
            "action": "Chưa có trạng thái cũ để khôi phục",
            "reply": "Hiện chưa có trạng thái đèn trước đó để quay lại.",
            "intent_tag": "undo",
        }

    # 2. Local Negation Guard (prevent 'đừng tắt đèn' / 'không cần bật đèn' from executing opposite!)
    if _has_negation_for(cmd, r"tắt|ngắt"):
        return {
            "lamp_cmd": None,
            "action": "Giữ nguyên đèn (phát hiện phủ định 'không/đừng tắt')",
            "reply": "Vâng, tôi sẽ giữ nguyên đèn và không tắt.",
            "intent_tag": "negation",
        }
    if _has_negation_for(cmd, r"bật|mở"):
        return {
            "lamp_cmd": None,
            "action": "Giữ nguyên đèn (phát hiện phủ định 'không/đừng bật')",
            "reply": "Vâng, tôi sẽ không bật đèn.",
            "intent_tag": "negation",
        }
    if _has_negation_for(cmd, r"giảm|tăng|chỉnh|đổi"):
        return {
            "lamp_cmd": None,
            "action": "Giữ nguyên cài đặt đèn (phát hiện câu phủ định)",
            "reply": "Vâng, tôi giữ nguyên cài đặt ánh sáng hiện tại.",
            "intent_tag": "negation",
        }

    # 3. Live Sensor & Status Queries (using real-time ESP32 telemetry)
    if any(k in cmd for k in ["nhiệt độ", "độ ẩm", "bao nhiêu độ", "nóng không", "thời tiết phòng"]):
        t = float(telemetry.get("temperature", 0.0))
        h = float(telemetry.get("humidity", 0.0))
        return {
            "lamp_cmd": None,
            "action": f"Đọc cảm biến BME280 ({t:.1f}°C, {h:.0f}%)",
            "reply": f"Nhiệt độ phòng hiện tại là {t:.1f} độ C và độ ẩm là {h:.0f} phần trăm.",
            "intent_tag": "sensor_env",
        }

    if any(k in cmd for k in ["ánh sáng phòng", "ánh sáng hiện tại", "cường độ ánh sáng", "độ sáng phòng", "bao nhiêu lux", "phòng có tối", "phòng có sáng"]):
        lux = float(telemetry.get("lux", 0.0))
        desc = "khá tối" if lux < 40 else ("vừa phải" if lux < 180 else "đủ sáng")
        return {
            "lamp_cmd": None,
            "action": f"Đọc cảm biến BH1750 ({lux:.0f} Lux)",
            "reply": f"Cường độ ánh sáng quanh bàn hiện là {lux:.0f} lux, không gian đang {desc}.",
            "intent_tag": "sensor_lux",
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
            "intent_tag": "sensor_tof",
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
            "intent_tag": "sensor_study",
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
            "intent_tag": "sensor_power",
        }

    if any(k in cmd for k in ["mấy giờ", "bây giờ là mấy giờ", "thời gian hiện tại"]):
        now_hm = time.strftime("%H giờ %M phút")
        return {
            "lamp_cmd": None,
            "action": f"Xem giờ ({time.strftime('%H:%M')})",
            "reply": f"Bây giờ là {now_hm}.",
            "intent_tag": "time",
        }

    # 4. Natural Situational / Eye-Comfort Context (Implicit Intents)
    if any(k in cmd for k in ["chói mắt", "chói quá", "sáng quá", "lóa mắt", "hơi chói", "chói lắm"]):
        base_br = curr_br if curr_br > 0 else 80
        br = max(25, base_br - 25)
        cct = 3500 if curr_cct >= 4500 else curr_cct
        return {
            "lamp_cmd": (1, br, cct, 5),
            "action": f"Dịu sáng chống chói ({br}%, {cct}K)",
            "reply": f"Tôi đã giảm độ sáng xuống {br} phần trăm và chỉnh ánh sáng dịu hơn để đỡ chói mắt.",
            "intent_tag": "dimmer",
            "expect_followup": True,
        }

    if any(k in cmd for k in ["tối quá", "mờ quá", "không thấy đường", "tối om", "hơi tối"]):
        base_br = curr_br if curr_br > 0 else 50
        br = min(100, max(75, base_br + 25))
        cct = 4500 if curr_cct < 3500 else curr_cct
        return {
            "lamp_cmd": (1, br, cct, 5),
            "action": f"Tăng sáng bù tối ({br}%, {cct}K)",
            "reply": f"Tôi đã tăng độ sáng lên {br} phần trăm để bạn nhìn rõ hơn.",
            "intent_tag": "brighter",
            "expect_followup": True,
        }

    if any(k in cmd for k in ["không thấy chữ", "khó nhìn", "không nhìn rõ", "mờ chữ"]):
        lux_val = float(telemetry.get("lux", 0.0) or 0.0)
        lux_note = f" Ánh sáng phòng hiện chỉ {lux_val:.0f} lux." if 0 < lux_val < 120 else ""
        return {
            "lamp_cmd": (1, 75, 4200, 1),
            "action": "Ngữ cảnh khó nhìn -> Chế độ Đọc Sách (75%, 4200K)",
            "reply": f"Tôi đã tăng sáng lên 75 phần trăm chế độ đọc sách cho dễ nhìn chữ.{lux_note}",
            "intent_tag": "brighter",
            "expect_followup": True,
        }

    if any(k in cmd for k in ["mỏi mắt", "nhức mắt", "đau mắt", "cay mắt", "dịu mắt"]):
        mins = int(telemetry.get("session_sec", 0)) // 60
        extra = f" Bạn đã ngồi học {mins} phút rồi, nhớ nhìn ra xa thư giãn mắt nhé." if mins >= 25 else ""
        return {
            "lamp_cmd": (1, 55, 3500, 3),
            "action": "Ánh sáng dịu bảo vệ mắt (55%, 3500K)",
            "reply": f"Tôi đã chuyển sang ánh sáng vàng dịu 3500K mức 55 phần trăm để giúp mắt dễ chịu hơn.{extra}",
            "intent_tag": "warmer",
            "expect_followup": True,
        }

    # 5. Follow-up Contextual Continuation ("thêm chút nữa", "nữa đi", "nữa")
    if any(k in cmd for k in ["thêm chút nữa", "chút nữa", "nữa đi", "mạnh hơn chút"]) and last_intent in (
        "brighter",
        "dimmer",
        "warmer",
        "cooler",
    ):
        if last_intent == "brighter":
            br = min(100, max(20, curr_br) + 15)
            return {
                "lamp_cmd": (1, br, curr_cct, 5),
                "action": f"Tăng sáng tiếp ({br}%)",
                "reply": f"Đã tăng độ sáng thêm lên {br} phần trăm.",
                "intent_tag": "brighter",
                "expect_followup": True,
            }
        if last_intent == "dimmer":
            br = max(10, curr_br - 15)
            return {
                "lamp_cmd": (1, br, curr_cct, 5),
                "action": f"Giảm sáng tiếp ({br}%)",
                "reply": f"Đã giảm độ sáng thêm xuống {br} phần trăm.",
                "intent_tag": "dimmer",
                "expect_followup": True,
            }
        if last_intent == "warmer":
            cct = max(2700, curr_cct - 500)
            return {
                "lamp_cmd": (1, max(20, curr_br), cct, 5),
                "action": f"Chỉnh ấm thêm ({cct}K)",
                "reply": f"Đã chỉnh ánh sáng ấm thêm ở mức {cct}K.",
                "intent_tag": "warmer",
                "expect_followup": True,
            }
        if last_intent == "cooler":
            cct = min(6500, curr_cct + 500)
            return {
                "lamp_cmd": (1, max(20, curr_br), cct, 5),
                "action": f"Chỉnh trắng thêm ({cct}K)",
                "reply": f"Đã chỉnh ánh sáng trắng hơn ở mức {cct}K.",
                "intent_tag": "cooler",
                "expect_followup": True,
            }

    # 6. Multi-Intent Compound Control (combines Preset + Relative/Absolute % + Explicit Kelvin + Warm/Cool + Power)
    m_pct = re.search(r"(\d{1,3})\s*(%|phần trăm)", cmd)
    if not m_pct:
        # Also allow spoken bare brightness numbers after brightness verbs (e.g. "đặt độ sáng 70")
        m_pct = re.search(r"(?:độ\s+sáng|mức\s+sáng|sáng\s+lên|sáng\s+xuống|sáng\s+mức)\s+(\d{1,3})\b", cmd)
    pct_val = int(m_pct.group(1)) if m_pct else None

    # Detect Relative vs Absolute % ("tăng thêm 20%" vs "tăng lên 80%" / "chỉnh 65%")
    pct_mode = None  # "abs" | "rel_up" | "rel_down"
    if pct_val is not None:
        prefix = cmd[: m_pct.start()]
        is_explicit_abs = re.search(r"\b(?:lên|xuống|thành|mức|còn|đến|tới|đặt|chỉnh|về)\s*$", prefix.strip()) is not None
        if not is_explicit_abs and re.search(r"\b(?:tăng|thêm|cộng|sáng\s+thêm|sáng\s+hơn)\b", prefix):
            pct_mode = "rel_up"
        elif not is_explicit_abs and re.search(r"\b(?:giảm|bớt|trừ|hạ\s+bớt|tối\s+bớt)\b", prefix):
            pct_mode = "rel_down"
        else:
            pct_mode = "abs"

    m_cct = re.search(r"\b(\d{4})\s*(?:k|kelvin)\b", cmd)
    explicit_cct = max(2700, min(6500, int(m_cct.group(1)))) if m_cct else None

    preset_hit = None
    if any(k in cmd for k in ["học bài", "học tập", "chế độ học", "ôn thi"]):
        preset_hit = ("Học Tập", 80, 5000, 0, "Đã chuyển sang chế độ Học Tập với độ sáng 80 phần trăm và ánh sáng trắng 5000K.")
    elif any(k in cmd for k in ["đọc sách", "chế độ đọc"]):
        preset_hit = ("Đọc Sách", 70, 4000, 1, "Đã bật chế độ Đọc Sách ánh sáng trung tính 4000K giúp dịu mắt.")
    elif any(k in cmd for k in ["máy tính", "chế độ làm việc", "lập trình"]):
        preset_hit = ("Máy Tính", 40, 4000, 2, "Đã chuyển sang chế độ Máy Tính độ sáng 40 phần trăm để giảm chói màn hình.")
    elif any(k in cmd for k in ["thư giãn", "nghỉ ngơi", "chế độ chill"]):
        preset_hit = ("Thư Giãn", 35, 3000, 3, "Đã bật chế độ Thư Giãn với ánh sáng vàng ấm 3000K nhẹ nhàng.")
    elif any(k in cmd for k in ["ban đêm", "đèn ngủ"]):
        preset_hit = ("Ban Đêm", 10, 2700, 4, "Đã chuyển sang chế độ Ban Đêm dịu nhẹ 10 phần trăm. Chúc bạn ngủ ngon.")

    want_warm = any(k in cmd for k in ["vàng ấm", "ánh sáng vàng", "màu vàng", "ấm hơn", "màu ấm", "vàng dịu"])
    want_cool = any(k in cmd for k in ["trắng lạnh", "ánh sáng trắng", "màu trắng", "lạnh hơn", "trắng sáng", "màu lạnh"])
    want_brighter = any(k in cmd for k in ["tăng sáng", "sáng hơn", "sáng lên", "tăng độ sáng", "sáng thêm"])
    want_dimmer = any(k in cmd for k in ["giảm sáng", "tối hơn", "giảm độ sáng", "bớt sáng", "giảm bớt", "dịu bớt"])
    want_off = any(k in cmd for k in ["tắt đèn", "tắt đi", "tắt nguồn"]) or _match_standalone_word(
        cmd, "tắt", exclude_phrases=("viết tắt", "đi tắt", "tắt thở", "lối tắt", "đường tắt", "tắt nhắc")
    )
    want_on = any(k in cmd for k in ["bật đèn", "mở đèn", "bật lên"]) or _match_standalone_word(
        cmd, "bật", exclude_phrases=("nổi bật", "bật cười", "bật mí", "bật khóc", "bật ngửa", "bật nhắc")
    )

    # Pure preset (no extra % or color override; explicit 'tắt' takes priority over preset)
    if preset_hit and not want_off and pct_val is None and explicit_cct is None and not want_warm and not want_cool and not want_brighter and not want_dimmer:
        p_name, p_br, p_cct, p_md, p_reply = preset_hit
        return {
            "lamp_cmd": (1, p_br, p_cct, p_md),
            "action": f"Chế độ {p_name} ({p_br}%, {p_cct}K)",
            "reply": p_reply,
            "intent_tag": f"preset_{p_md}",
        }

    # Any combination of explicit/relative %, explicit Kelvin, preset override, warm/cool, brighter/dimmer
    if pct_val is not None or explicit_cct is not None or preset_hit or want_warm or want_cool or want_brighter or want_dimmer:
        target_br = curr_br if curr_br > 0 else 50
        target_cct = curr_cct
        target_mode = 5
        intent_tag = "adjust"
        desc_parts = []

        if preset_hit:
            p_name, p_br, p_cct, p_md, _ = preset_hit
            target_br, target_cct, target_mode = p_br, p_cct, p_md
            desc_parts.append(f"chế độ {p_name}")

        if pct_val is not None:
            if pct_mode == "rel_up":
                target_br = min(100, target_br + pct_val)
                desc_parts.append(f"tăng thêm {pct_val} phần trăm lên {target_br} phần trăm")
                intent_tag = "brighter"
            elif pct_mode == "rel_down":
                target_br = max(5, target_br - pct_val)
                desc_parts.append(f"giảm bớt {pct_val} phần trăm còn {target_br} phần trăm")
                intent_tag = "dimmer"
            else:
                target_br = max(5, min(100, pct_val))
                desc_parts.append(f"độ sáng {target_br} phần trăm")
                intent_tag = "brighter" if target_br >= curr_br else "dimmer"
        elif want_brighter:
            target_br = min(100, max(20, target_br) + 20)
            desc_parts.append(f"tăng sáng lên {target_br} phần trăm")
            intent_tag = "brighter"
        elif want_dimmer:
            target_br = max(10, target_br - 20)
            desc_parts.append(f"giảm sáng còn {target_br} phần trăm")
            intent_tag = "dimmer"

        if explicit_cct is not None:
            target_cct = explicit_cct
            desc_parts.append(f"nhiệt màu {target_cct}K")
            intent_tag = "warmer" if target_cct < curr_cct else "cooler"
        elif want_warm:
            target_cct = 2700
            desc_parts.append("ánh sáng vàng ấm 2700K")
            intent_tag = "warmer"
        elif want_cool:
            target_cct = 6000
            desc_parts.append("ánh sáng trắng lạnh 6000K")
            intent_tag = "cooler"

        summary = ", ".join(desc_parts) if desc_parts else f"độ sáng {target_br}%, {target_cct}K"
        return {
            "lamp_cmd": (1, target_br, target_cct, target_mode),
            "action": f"Chỉnh đèn ({target_br}%, {target_cct}K)",
            "reply": f"Đã chỉnh đèn sang {summary}.",
            "intent_tag": intent_tag,
            "expect_followup": intent_tag in ("brighter", "dimmer", "warmer", "cooler"),
        }

    # 7. Simple Power OFF / ON
    if want_off:
        return {
            "lamp_cmd": (0, 0, curr_cct, curr_mode),
            "action": "Tắt đèn bàn",
            "reply": "Đã tắt đèn bàn.",
            "intent_tag": "power_off",
        }

    if want_on:
        br = max(50, curr_br) if curr_br == 0 else curr_br
        return {
            "lamp_cmd": (1, br, curr_cct, curr_mode),
            "action": f"Bật đèn ({br}%, {curr_cct}K)",
            "reply": f"Đã bật đèn ở mức sáng {br} phần trăm.",
            "intent_tag": "power_on",
        }

    # 7.5 State-Aware ASR Repair & Situational Life Context (works instantly even without LLM)
    if curr_pwr == 1 and re.search(r"\b(cắt|át|hắt|tát|đắt)\s+đèn\b", cmd):
        return {
            "lamp_cmd": (0, 0, curr_cct, curr_mode),
            "action": "Ngữ cảnh (sửa STT) -> Tắt đèn bàn",
            "reply": "Đã tắt đèn bàn.",
            "intent_tag": "ctx_repair_off",
        }
    if curr_pwr == 0 and re.search(r"\b(bắt|mắt|vật|bất)\s+đèn\b", cmd):
        br = max(50, curr_br) if curr_br == 0 else curr_br
        return {
            "lamp_cmd": (1, br, curr_cct, curr_mode),
            "action": f"Ngữ cảnh (sửa STT) -> Bật đèn ({br}%)",
            "reply": f"Đã bật đèn ở mức sáng {br} phần trăm.",
            "intent_tag": "ctx_repair_on",
        }
    if any(k in cmd for k in ("đi ngủ", "ngủ đây", "chuẩn bị ngủ", "muốn ngủ", "ngủ thôi", "buồn ngủ")):
        if "đèn ngủ" in cmd or "nhẹ" in cmd or "ban đêm" in cmd:
            return {
                "lamp_cmd": (1, 10, 2700, 4),
                "action": "Ngữ cảnh đi ngủ -> Chế độ Ban Đêm (10%, 2700K)",
                "reply": "Chúc bạn ngủ ngon, tôi đã chuyển sang chế độ đèn ngủ dịu nhẹ 10 phần trăm.",
                "intent_tag": "ctx_sleep_dim",
            }
        return {
            "lamp_cmd": (0, 0, curr_cct, curr_mode),
            "action": "Ngữ cảnh đi ngủ -> Tắt đèn bàn",
            "reply": "Chúc bạn ngủ ngon, tôi đã tắt đèn bàn giúp bạn.",
            "intent_tag": "ctx_sleep_off",
        }
    if any(k in cmd for k in ("mệt quá", "mỏi lưng", "đau lưng", "học lâu quá")):
        study_min = int(telemetry.get("session_sec", 0) or 0) // 60
        min_note = f" Bạn đã ngồi {study_min} phút rồi," if study_min > 0 else ""
        return {
            "lamp_cmd": (1, 35, 3000, 3),
            "action": "Ngữ cảnh nghỉ ngơi -> Chế độ Thư Giãn (35%, 3000K)",
            "reply": f"{min_note} tôi chuyển sang ánh sáng thư giãn 35 phần trăm, bạn đứng dậy vươn vai nghỉ vài phút nhé.".strip(),
            "intent_tag": "ctx_rest",
        }

    # 8. Layer 2: Structured AI LLM Context Analyzer & Nonsense Filter (Ollama Local-First -> Gemini fallback)
    if allow_llm:
        ai_res = call_ai_llm_with_context(command_text, telemetry, ctx.get("dialogue_history"), pending_q)
        if ai_res:
            return ai_res

    # 9. Local Nonsense / Noise Filter when AI LLM is unavailable: stay silent on meaningless gibberish
    if is_meaningless_transcript(cmd):
        return {
            "lamp_cmd": None,
            "action": f"Bỏ qua — Câu vô nghĩa/nhiễu: {command_text}",
            "reply": "",
            "intent_tag": "local_ignore",
            "ignore": True,
        }

    return {
        "lamp_cmd": None,
        "action": f"Nhận câu nói: {command_text}",
        "reply": "Tôi đã nghe rõ nhưng chưa có lệnh phù hợp. Bạn có thể nói bật đèn, tắt đèn, học bài, đọc sách, chói quá hoặc hỏi nhiệt độ phòng.",
        "intent_tag": "unknown",
        "ignore": False,
    }


class LanDiscoveryManager:
    """Manages UDP discovery broadcasts, incoming ACK handshakes, and UDP commands/audio to ESP32."""

    def __init__(self):
        self.running = True
        self.bound_lan_ip = get_local_lan_ip()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        except Exception:
            pass
        # Bind explicitly to the real LAN Wi-Fi interface so Windows never routes broadcasts
        # out virtual adapters (Radmin VPN / VMware / WSL)!
        if self.bound_lan_ip and self.bound_lan_ip != "127.0.0.1":
            try:
                self.sock.bind((self.bound_lan_ip, 0))
            except Exception:
                pass
        self.sock.settimeout(0.25)

    def _drain_discovery_acks(self):
        """Capture immediate [SHINE_ACK:...] replies returned to self.sock's ephemeral port."""
        now = time.time()
        while True:
            try:
                data, addr = self.sock.recvfrom(512)
            except (socket.timeout, BlockingIOError, OSError):
                break
            text = data.decode("utf-8", errors="ignore").strip()
            if text.startswith("[SHINE_ACK:"):
                content = text[11:-1] if text.endswith("]") else text[11:]
                parts = dict(kv.split("=", 1) for kv in content.split(",") if "=" in kv)
                with g_lock:
                    was_conn = g_lamp_state["is_connected"]
                    g_lamp_state["is_connected"] = True
                    g_lamp_state["lamp_ip"] = parts.get("ip", addr[0])
                    g_lamp_state["lamp_mac"] = parts.get("mac", "Unknown")
                    g_lamp_state["last_seen_ts"] = now
                if not was_conn:
                    print(f"[SERVER] Handshake Success (Direct ACK)! Paired with Smart Lamp at {addr[0]} (MAC: {parts.get('mac')})")

    def send_discover_broadcast(self):
        msg = b"[SHINE_DISCOVER]"
        lan_ip = get_local_lan_ip()
        # If primary LAN IP changed (e.g. switched Wi-Fi), recreate bound socket cleanly
        if lan_ip != self.bound_lan_ip and lan_ip != "127.0.0.1":
            try:
                self.sock.close()
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self.sock.bind((lan_ip, 0))
                self.sock.settimeout(0.25)
                self.bound_lan_ip = lan_ip
            except Exception:
                pass
        targets = get_all_broadcast_targets(lan_ip)
        for target_ip in targets:
            try:
                self.sock.sendto(msg, (target_ip, UDP_DISCOVERY_PORT))
            except Exception:
                pass
        self._drain_discovery_acks()

    def send_lamp_command(self, cmd_str):
        with g_lock:
            target_ip = g_lamp_state.get("lamp_ip")
        if not target_ip:
            return False
        payload = cmd_str.encode("utf-8")
        try:
            # Send exclusively on control/speaker port 12347 (eliminates duplicate NVS writes on ESP32!)
            self.sock.sendto(payload, (target_ip, UDP_SPEAKER_PORT))
            # Retry idempotent state commands over lossy Wi-Fi (NVS change-guard skips duplicate Flash writes)
            if cmd_str.startswith(("[SET_LAMP:", "[SET_DND:")):
                def _retry_send():
                    for delay_s in (0.06, 0.10):
                        time.sleep(delay_s)
                        try:
                            self.sock.sendto(payload, (target_ip, UDP_SPEAKER_PORT))
                        except Exception:
                            break
                threading.Thread(target=_retry_send, daemon=True).start()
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

    def stream_pcm_to_lamp_speaker(self, pcm_bytes: bytes, open_followup: bool = False):
        """
        Deliver arbitrary-length 16kHz 16-bit mono PCM losslessly to ESP32 MAX98357A.
        Stores PCM in a monotonic ring buffer (g_tts_buffers[id]) to eliminate overwrite races
        and signals [VOICE_PULL:16000:<bytes>] via UDP 12347.
        """
        global g_speaker_mute_until, g_latest_tts_pcm, g_tts_seq, g_followup_window_until
        if not pcm_bytes or len(pcm_bytes) < 4:
            return False
        with g_lock:
            target_ip = g_lamp_state.get("lamp_ip")
        if not target_ip:
            return False

        total_bytes = len(pcm_bytes) & (~1)
        payload = pcm_bytes[:total_bytes]
        duration_sec = total_bytes / float(AUDIO_SAMPLE_RATE * 2)

        with g_speaker_lock:
            g_tts_seq += 1
            tts_id = g_tts_seq
            g_latest_tts_pcm = payload
            g_tts_buffers[tts_id] = payload
            while len(g_tts_buffers) > 4:
                g_tts_buffers.popitem(last=False)
            # Include +1.7s margin (TCP handshake + 4KB prebuffer + 48ms acquire + 180ms tail + room reverb)
            mute_end = time.time() + duration_sec + 1.7
            g_speaker_mute_until = mute_end
            if open_followup:
                g_followup_window_until = mute_end + 6.0
            try:
                header = f"[VOICE_PULL:{AUDIO_SAMPLE_RATE}:{total_bytes}:{tts_id}]\n".encode("utf-8")
                self.sock.sendto(header, (target_ip, UDP_SPEAKER_PORT))
                print(
                    f"[SPEAKER TCP-PULL] id={tts_id} Signaled {total_bytes} bytes ({duration_sec:.2f}s, "
                    f"followup={open_followup}) to {target_ip}:{UDP_SPEAKER_PORT}"
                )
                return True
            except Exception as e:
                print(f"[SPEAKER TCP-PULL] Signal error: {e}")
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


def record_and_broadcast_voice_event(
    lan_mgr,
    cmd: str,
    reply: str,
    action: str,
    event_type: str,
    speak: bool = True,
    open_followup: bool = False,
):
    """Store reply in PC Hub state, sync to ESP32 QR dashboard, and optionally stream TTS to lamp speaker."""
    global g_voice_seq, g_followup_window_until
    time_str = time.strftime("%H:%M:%S")
    with g_lock:
        g_voice_seq += 1
        seq = g_voice_seq
        g_lamp_state["voice"]["seq"] = seq
        g_lamp_state["voice"]["status"] = "ĐANG CHỜ LỆNH" if (event_type == "wake" or open_followup) else (
            "ĐÃ PHẢN HỒI" if event_type in ("cmd", "proactive") else "BỎ QUA"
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
        is_user_priority = (event_type != "proactive")
        if is_user_priority:
            # Drop stale lower-priority proactive speech items so user reply speaks next immediately
            kept = []
            while True:
                try:
                    item = g_speaker_queue.get_nowait()
                    if item[2]:
                        kept.append(item)
                except queue.Empty:
                    break
            for item in kept[-2:]:
                try:
                    g_speaker_queue.put_nowait(item)
                except queue.Full:
                    break
        try:
            g_speaker_queue.put_nowait((reply, open_followup, is_user_priority))
        except queue.Full:
            pass
    elif open_followup:
        g_followup_window_until = time.time() + 6.0


def speaker_dispatch_worker(lan_mgr):
    """Single sequential speaker worker: synthesizes & streams one reply at a time with zero overwrite races."""
    global g_followup_window_until
    while True:
        reply, open_followup, _ = g_speaker_queue.get()
        try:
            # Wait cleanly if previous utterance is still playing on ESP32
            wait_sec = g_speaker_mute_until - time.time()
            if wait_sec > 0.05:
                time.sleep(min(wait_sec, 8.0))
            pcm = synthesize_vietnamese_pcm(reply)
            if pcm:
                lan_mgr.stream_pcm_to_lamp_speaker(pcm, open_followup=open_followup)
            else:
                if open_followup:
                    g_followup_window_until = time.time() + 6.5
                lan_mgr.send_lamp_command("PLAY_CHIME")
        except Exception as e:
            print(f"[SPEAKER WORKER] Error: {e}")
        finally:
            g_speaker_queue.task_done()


def handle_recognized_speech_text(lan_mgr, raw_text: str, force_command: bool = False):
    """Apply Alexa-style wake-word + 6s multi-turn follow-up gating, execute command, and stream reply."""
    global g_wake_window_until, g_followup_window_until, g_speaker_mute_until
    global g_prev_lamp_cmd, g_last_adjust_intent, g_pending_question, g_proactive_dnd_until
    now = time.time()
    text = disambiguate_vietnamese_homophones(raw_text)
    if not text:
        return

    has_wake, wake_word, remainder = check_wake_word(text)
    in_followup = now < g_followup_window_until
    in_wake_window = (now < g_wake_window_until) or in_followup or force_command

    if has_wake and not remainder and not force_command:
        g_wake_window_until = now + 8.0
        g_followup_window_until = 0.0
        g_speaker_mute_until = now + 1.25  # Prevent wake-chime echo from polluting the 8s command window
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
        g_followup_window_until = 0.0
        target_cmd = remainder if (has_wake and remainder) else text
        with g_lock:
            telemetry_copy = dict(g_lamp_state["telemetry"])
            active_pending = (
                dict(g_pending_question)
                if (isinstance(g_pending_question, dict) and now < g_pending_question.get("expires_at", 0.0))
                else None
            )
            ctx_copy = {
                "prev_lamp_cmd": g_prev_lamp_cmd,
                "last_intent": g_last_adjust_intent,
                "dialogue_history": list(g_dialogue_memory),
                "pending_question": active_pending,
            }
        result = interpret_vietnamese_command(target_cmd, telemetry_copy, context=ctx_copy)

        if result.get("ignore"):
            record_and_broadcast_voice_event(
                lan_mgr,
                cmd=text,
                reply="",
                action=result.get("action") or "Bỏ qua — Câu vô nghĩa/nhiễu ngữ cảnh",
                event_type="ignore",
                speak=False,
            )
            print(f"[VOICE] Context filter ignored meaningless speech: '{text}'")
            return

        if "dnd_minutes" in result:
            mins = int(result.get("dnd_minutes") or 0)
            g_proactive_dnd_until = (now + mins * 60.0) if mins > 0 else 0.0
            lan_mgr.send_lamp_command(f"[SET_DND:{1 if mins > 0 else 0}]")

        if result["lamp_cmd"] is not None:
            pwr, br, cct, md = result["lamp_cmd"]
            with g_lock:
                # Snapshot previous lamp state before overwriting (enables "quay lại chế độ cũ"!)
                old_pwr = 1 if telemetry_copy.get("lamp_power", telemetry_copy.get("brightness", 0) > 0) else 0
                old_br = int(telemetry_copy.get("brightness", 0) or 0)
                old_cct = int(telemetry_copy.get("cct", 4000) or 4000)
                old_md = int(telemetry_copy.get("mode", 0) or 0)
                if (old_pwr, old_br, old_cct, old_md) != (pwr, br, cct, md):
                    g_prev_lamp_cmd = (old_pwr, old_br, old_cct, old_md)
                g_lamp_state["telemetry"]["lamp_power"] = pwr
                g_lamp_state["telemetry"]["brightness"] = br
                g_lamp_state["telemetry"]["cct"] = cct
                g_lamp_state["telemetry"]["mode"] = md
            lan_mgr.send_lamp_command(f"[SET_LAMP:{pwr}:{br}:{cct}:{md}]")

        tag = result.get("intent_tag", "")
        open_followup = bool(result.get("expect_followup", False))
        with g_lock:
            if tag in ("brighter", "dimmer", "warmer", "cooler"):
                g_last_adjust_intent = tag
            if result.get("clear_pending") or tag in ("close_chat", "power_off"):
                g_pending_question = None
            elif result.get("suggested_cmd") and result.get("reply"):
                g_pending_question = {
                    "question": result["reply"],
                    "suggested_cmd": result["suggested_cmd"],
                    "expires_at": now + 20.0,
                }
                open_followup = True
            if result.get("reply"):
                g_dialogue_memory.append((target_cmd, result["reply"]))

        record_and_broadcast_voice_event(
            lan_mgr,
            cmd=text,
            reply=result["reply"],
            action=result["action"],
            event_type="cmd",
            speak=True,
            open_followup=open_followup,
        )
        print(f"[VOICE] Executed '{text}' -> {result['action']} (followup={open_followup}) | Reply: {result['reply']}")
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


class ProactiveCompanionEngine:
    """
    2-Way Proactive Companion Engine (runs on PC Server with 0 load on ESP32).
    Coordinates cleanly with ESP32 offline_reflex.h using strict cooldowns & DND mode:
      1. Arrival Greeting (after >=60s absence + 1.8s delay after ESP32 chime): offers Study Mode if dark & off
      2. Sustained Hunching (<25cm for >=12s, cooldown 4m): gentle spoken posture nudge
      3. Study Overdue (session >=45m, cooldown 15m): asks if user wants Relax Mode + opens 6s follow-up
      4. Environment Comfort (temp >=33C or hum >=82%, cooldown 30m): gentle room-comfort note
    """

    def __init__(self):
        self.prev_presence = False
        self.absent_since = 0.0
        self.hunch_start = 0.0
        self.last_greet_ts = 0.0
        self.last_posture_ts = 0.0
        self.last_overdue_ts = 0.0
        self.last_env_ts = 0.0

    def evaluate(self, telemetry: dict, now: float, is_connected: bool, dnd_until: float, busy: bool):
        """Pure state evaluation returning None or {action, reply, suggested_cmd, open_followup}."""
        if not is_connected or busy or now < dnd_until:
            return None

        presence = bool(telemetry.get("presence", False))
        dist = float(telemetry.get("distance_cm", 0.0) or 0.0)
        lux = float(telemetry.get("lux", 0.0) or 0.0)
        temp = float(telemetry.get("temperature", 0.0) or 0.0)
        hum = float(telemetry.get("humidity", 0.0) or 0.0)
        sec = int(telemetry.get("session_sec", 0) or 0)
        overdue = bool(telemetry.get("overdue", False)) or (sec >= 2700)
        lamp_on = bool(telemetry.get("lamp_power", int(telemetry.get("brightness", 0) or 0) > 0))

        # Track genuine absence (>=60s) vs arrival
        if not presence:
            if self.absent_since == 0.0:
                self.absent_since = now
            self.hunch_start = 0.0
            self.prev_presence = False
            return None

        # 1. Genuine Arrival after >=60s absence (cooldown 30m)
        if not self.prev_presence and self.absent_since > 0.0 and (now - self.absent_since >= 60.0):
            self.prev_presence = True
            self.absent_since = 0.0
            if self.last_greet_ts == 0.0 or (now - self.last_greet_ts >= 1800.0):
                self.last_greet_ts = now
                hour = time.localtime(now).tm_hour
                period = "buổi sáng" if hour < 12 else ("buổi chiều" if hour < 18 else "buổi tối")
                if not lamp_on and 0.0 <= lux < 45.0:
                    return {
                        "action": "Chào đón chủ động — Gợi ý bật đèn học",
                        "reply": f"Chào bạn {period}, bàn học đang hơi tối. Bạn có muốn tôi bật chế độ Học Tập không?",
                        "suggested_cmd": (1, 80, 5000, 0),
                        "open_followup": True,
                    }
                return {
                    "action": "Chào đón chủ động khi ngồi vào bàn",
                    "reply": f"Chào bạn {period}, chúc bạn học tập thật hiệu quả nhé.",
                    "suggested_cmd": None,
                    "open_followup": False,
                }
        self.prev_presence = True
        self.absent_since = 0.0

        # 2. Sustained Hunching (<25cm continuously >=12s -> after ESP32's 3s gentle chime, cooldown 4m)
        if 1.0 <= dist < 25.0:
            if self.hunch_start == 0.0:
                self.hunch_start = now
            elif (now - self.hunch_start >= 12.0) and (self.last_posture_ts == 0.0 or (now - self.last_posture_ts >= 240.0)):
                self.last_posture_ts = now
                return {
                    "action": f"Nhắc tư thế chủ động ({dist:.0f}cm)",
                    "reply": "Bạn đang cúi hơi sát bàn rồi, ngồi thẳng lưng và lùi ra một chút cho đỡ mỏi mắt nhé.",
                    "suggested_cmd": None,
                    "open_followup": False,
                }
        else:
            self.hunch_start = 0.0

        # 3. 45-min Study Overdue -> Ask if user wants Relax Mode (cooldown 15m)
        if overdue and (self.last_overdue_ts == 0.0 or (now - self.last_overdue_ts >= 900.0)):
            self.last_overdue_ts = now
            mins = max(45, sec // 60)
            return {
                "action": f"Nhắc nghỉ mắt chủ động ({mins} phút)",
                "reply": f"Bạn đã ngồi học liên tục {mins} phút rồi, có muốn tôi chuyển sang chế độ Thư Giãn nghỉ mắt không?",
                "suggested_cmd": (1, 35, 3000, 3),
                "open_followup": True,
            }

        # 4. Environment Comfort Alert (high heat/humidity, cooldown 30m)
        if (temp >= 33.0 or hum >= 82.0) and (self.last_env_ts == 0.0 or (now - self.last_env_ts >= 1800.0)):
            self.last_env_ts = now
            return {
                "action": f"Nhắc môi trường phòng ({temp:.1f}°C, {hum:.0f}%)",
                "reply": f"Phòng đang hơi nóng ẩm khoảng {temp:.0f} độ C, bạn nhớ uống nước và mở thoáng phòng nhé.",
                "suggested_cmd": None,
                "open_followup": False,
            }

        return None


def proactive_companion_worker(lan_mgr, engine: ProactiveCompanionEngine):
    """Background worker evaluating telemetry every 2s for 2-way proactive companionship."""
    global g_pending_question
    while True:
        time.sleep(2.0)
        try:
            now = time.time()
            with g_lock:
                connected = bool(g_lamp_state["is_connected"])
                tel = dict(g_lamp_state["telemetry"])
                busy = (
                    now < g_speaker_mute_until
                    or now < g_wake_window_until
                    or now < g_followup_window_until
                    or now < g_ptt_listen_until
                )
            event = engine.evaluate(tel, now, connected, g_proactive_dnd_until, busy)
            if event:
                if event.get("suggested_cmd"):
                    with g_lock:
                        g_pending_question = {
                            "question": event["reply"],
                            "suggested_cmd": event["suggested_cmd"],
                            "expires_at": now + 20.0,
                        }
                record_and_broadcast_voice_event(
                    lan_mgr,
                    cmd="(Đèn chủ động tương tác)",
                    reply=event["reply"],
                    action=event["action"],
                    event_type="proactive",
                    speak=True,
                    open_followup=bool(event.get("open_followup", False)),
                )
                print(f"[PROACTIVE] {event['action']} | Reply: {event['reply']}")
        except Exception as e:
            print(f"[PROACTIVE] Worker error: {e}")


def process_inmp441_utterance(lan_mgr, raw_pcm: bytes, force_command: bool = False):
    """Run Vietnamese N-Best Google STT + homophone disambiguation on a captured INMP441 utterance."""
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
        raw_stt = recognizer.recognize_google(audio_data, language="vi-VN", show_all=True)
        text = select_best_vietnamese_transcript(raw_stt)
        if text:
            print(f"[STT INMP441] Best N-Best transcript (ptt={force_command}): '{text}'")
            handle_recognized_speech_text(lan_mgr, text, force_command=force_command)
        elif force_command:
            record_and_broadcast_voice_event(
                lan_mgr,
                cmd="(Không nghe rõ)",
                reply="Tôi chưa nghe rõ lệnh của bạn, bạn nói lại gần mic giúp tôi nhé.",
                action="Bấm nói — Không nhận diện được lời nói",
                event_type="ignore",
                speak=False,
            )
    except sr.UnknownValueError:
        if force_command:
            record_and_broadcast_voice_event(
                lan_mgr,
                cmd="(Không nghe rõ)",
                reply="Tôi chưa nghe rõ lệnh của bạn, bạn nói lại gần mic giúp tôi nhé.",
                action="Bấm nói — Không nhận diện được lời nói",
                event_type="ignore",
                speak=False,
            )
    except Exception as e:
        print(f"[STT INMP441] Recognition error: {e}")


def udp_audio_receiver(lan_mgr):
    """
    Listens EXCLUSIVELY on UDP 12345 for 16kHz 16-bit mono PCM streamed from ESP32 INMP441.
    Uses adaptive noise-floor VAD + 110Hz HPF so room noise never slices sentences at 6.5s.
    Never opens laptop or browser microphone.
    """
    global g_ptt_listen_until
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    except Exception:
        pass
    sock.bind(("0.0.0.0", UDP_AUDIO_PORT))
    sock.settimeout(0.5)
    print(f"[SERVER] Hardware INMP441 Audio Listener bound to UDP port {UDP_AUDIO_PORT} (Single Mic Mode)")

    pre_roll = collections.deque(maxlen=10)
    speech_buf = bytearray()
    is_speaking = False
    ptt_session_active = False
    ptt_heard_voice = False
    silence_pkts = 0
    speech_start_ts = 0.0
    noise_floor_rms = 85.0

    def _dispatch_utterance(buf_bytes: bytes, force_cmd: bool):
        if len(buf_bytes) >= int(AUDIO_SAMPLE_RATE * 2 * 0.35):
            threading.Thread(
                target=process_inmp441_utterance,
                args=(lan_mgr, buf_bytes, force_cmd),
                daemon=True,
            ).start()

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
                was_ptt = ptt_session_active
                is_speaking = False
                ptt_session_active = False
                ptt_heard_voice = False
                silence_pkts = 0
                g_ptt_listen_until = 0.0
                _dispatch_utterance(payload, was_ptt)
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
            ptt_session_active = False
            ptt_heard_voice = False
            speech_buf.clear()
            continue

        clean_pkt = highpass_filter_pcm(data, cutoff_hz=110.0)
        peak, rms, wave_pts, spec_bins = compute_pcm_metrics(clean_pkt)
        rms_thresh = max(95.0, noise_floor_rms * 1.75)
        peak_thresh = max(320, int(noise_floor_rms * 3.6))
        is_voice = (rms >= rms_thresh) or (peak >= peak_thresh and rms >= noise_floor_rms * 1.35)

        if not is_speaking and not is_voice:
            noise_floor_rms = max(35.0, min(260.0, noise_floor_rms * 0.94 + rms * 0.06))

        is_loopback = addr[0] in ("127.0.0.1", "::1")
        with g_lock:
            if not is_loopback:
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

        ptt_active_now = (now < g_ptt_listen_until)

        if ptt_active_now and not ptt_session_active:
            ptt_session_active = True
            ptt_heard_voice = is_voice
            is_speaking = True
            speech_start_ts = now
            speech_buf.clear()
            for pr in pre_roll:
                speech_buf.extend(pr)
            speech_buf.extend(data)
            silence_pkts = 0
            continue

        if not is_speaking:
            pre_roll.append(data)
            if is_voice:
                is_speaking = True
                ptt_session_active = False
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
                if ptt_session_active:
                    ptt_heard_voice = True
            else:
                silence_pkts += 1

            dur = now - speech_start_ts
            if ptt_session_active:
                done_ptt = (ptt_heard_voice and silence_pkts >= 20 and dur >= 0.8) or (now >= g_ptt_listen_until) or (dur >= 8.5)
                if done_ptt:
                    payload = bytes(speech_buf)
                    speech_buf.clear()
                    is_speaking = False
                    ptt_session_active = False
                    ptt_heard_voice = False
                    silence_pkts = 0
                    g_ptt_listen_until = 0.0
                    _dispatch_utterance(payload, True)
            elif (silence_pkts >= 24 and dur >= 0.55) or (dur >= 10.0):
                payload = bytes(speech_buf)
                speech_buf.clear()
                is_speaking = False
                silence_pkts = 0
                _dispatch_utterance(payload, False)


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
                <input id="testCmdInput" class="cmd-input" type="text" placeholder="Gửi thử câu lệnh văn bản hoặc bấm nút bên cạnh để nói trực tiếp vào mic đèn...">
                <button type="button" id="pttBtn" class="btn" onclick="startPttListen()" style="background: rgba(56, 189, 248, 0.22); border-color: #38bdf8; color: #e0f2fe;">Bấm Để Nói (Mic Đèn)</button>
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

        function startPttListen() {
            const btn = document.getElementById('pttBtn');
            btn.disabled = true;
            btn.innerText = 'Đang thu từ Mic Đèn...';
            btn.style.background = 'rgba(244, 63, 94, 0.35)';
            btn.style.borderColor = '#fb7185';
            fetch('/api/ptt_listen', { method: 'POST' })
                .finally(() => {
                    setTimeout(() => {
                        btn.disabled = false;
                        btn.innerText = 'Bấm Để Nói (Mic Đèn)';
                        btn.style.background = 'rgba(56, 189, 248, 0.22)';
                        btn.style.borderColor = '#38bdf8';
                    }, 4600);
                });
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

        elif url.path == "/api/tts_pcm":
            qs = urllib.parse.parse_qs(url.query)
            req_id = qs.get("id", [None])[0]
            with g_speaker_lock:
                if req_id and req_id.isdigit() and int(req_id) in g_tts_buffers:
                    pcm_data = g_tts_buffers[int(req_id)]
                else:
                    pcm_data = g_latest_tts_pcm
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(pcm_data)))
            self.end_headers()
            if pcm_data:
                try:
                    self.wfile.write(pcm_data)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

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

        elif url.path == "/api/ptt_listen":
            global g_ptt_listen_until
            g_ptt_listen_until = time.time() + 4.5
            if self.lan_mgr:
                record_and_broadcast_voice_event(
                    self.lan_mgr,
                    cmd="(Đang lắng nghe...)",
                    reply="Mời bạn nói lệnh trực tiếp vào micro INMP441 trên đèn (không cần từ khóa Đèn ơi).",
                    action="Bấm để nói — Đang thu 4.5s từ Mic Đèn",
                    event_type="wake",
                    speak=False,
                )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ptt_listening","seconds":4.5}')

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
    ollama_model = load_local_env_var("OLLAMA_MODEL", "qwen2.5:3b")
    gemini_ready = bool(load_local_env_var("GEMINI_API_KEY"))
    print(f"[SERVER] Local PC IP: {local_ip}")
    print(
        f"[SERVER] STT(N-Best)={HAS_SR} | AI_Primary=Ollama({ollama_model}) | "
        f"AI_Fallback_Gemini={'READY' if gemini_ready else 'Optional(.env)'} | "
        f"TTS(Edge={HAS_EDGE_TTS}, Google=True, Cache=LRU40) | AudioDecode={HAS_MINIAUDIO}"
    )

    lan_mgr = LanDiscoveryManager()
    LocalHubRequestHandler.lan_mgr = lan_mgr
    proactive_engine = ProactiveCompanionEngine()

    threading.Thread(target=warmup_ollama_model, daemon=True).start()
    threading.Thread(target=speaker_dispatch_worker, args=(lan_mgr,), daemon=True).start()
    threading.Thread(target=udp_telemetry_listener, args=(lan_mgr,), daemon=True).start()
    threading.Thread(target=udp_audio_receiver, args=(lan_mgr,), daemon=True).start()
    threading.Thread(target=lan_mgr.discovery_worker, daemon=True).start()
    threading.Thread(target=proactive_companion_worker, args=(lan_mgr, proactive_engine), daemon=True).start()

    httpd = ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), LocalHubRequestHandler)
    httpd.daemon_threads = True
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
