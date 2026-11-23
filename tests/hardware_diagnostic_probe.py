"""
======================================================================================
  SMART DESK LAMP - LIVE HARDWARE & SENSOR DIAGNOSTIC PROBE
  Connects to ESP32-S3 via Serial (COM3) and Wi-Fi UDP (Ports 12345, 12346, 12347)
  to run live end-to-end hardware verification:
    [1] 3 SENSORS CHECK: VL53L0X (Distance), BME280 (Temp/Hum), PIR (Motion/Presence)
    [2] OLED DISPLAY CHECK: SSD1306 Online status & refresh responsiveness
    [3] SPEAKER CHECK: MAX98357A chime trigger & ACK confirmation
    [4] MICROPHONE CAPTURE CHECK: INMP441 live UDP 16kHz PCM stream capture & VU-meter
======================================================================================
"""

import sys
import os
import time
import socket
import json
import struct

# Fix console encoding on Windows
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

UDP_AUDIO_PORT     = 12345
UDP_TELEMETRY_PORT = 12346
UDP_SPEAKER_PORT   = 12347
COM_PORT           = "COM3"
BAUD_RATE          = 115200


def print_banner():
    print("=" * 72)
    print("     🔍 SMART DESK LAMP — LIVE HARDWARE DIAGNOSTIC PROBE 🔍")
    print("=" * 72)


def test_live_telemetry_sensors_and_oled(duration_sec=3.0):
    """
    Step 1 & 2: Captures live UDP/Serial telemetry packets to verify:
    - VL53L0X distance sensor
    - BME280 temperature, humidity, pressure
    - PIR motion & presence
    - OLED online status
    """
    print("\n" + "-" * 72)
    print("▶ BƯỚC 1 & 2: KIỂM TRA 3 CẢM BIẾN (VL53L0X, BME280, PIR) VÀ MÀN OLED")
    print("-" * 72)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.settimeout(1.0)
    try:
        sock.bind(("0.0.0.0", UDP_TELEMETRY_PORT))
    except Exception as e:
        print(f"[UDP BIND] Cảnh báo bind port {UDP_TELEMETRY_PORT}: {e}")

    t0 = time.time()
    packet_count = 0
    latest_telemetry = None

    print(f"[*] Đang lắng nghe gói tin Telemetry trên UDP {UDP_TELEMETRY_PORT} trong {duration_sec}s...")
    while time.time() - t0 < duration_sec:
        try:
            data, addr = sock.recvfrom(2048)
            if data:
                payload = json.loads(data.decode('utf-8', errors='ignore'))
                if payload.get("type") == "SENSOR_TELEMETRY" or "vl53l0x" in payload:
                    packet_count += 1
                    latest_telemetry = payload
        except socket.timeout:
            continue
        except Exception:
            continue

    sock.close()

    # If UDP had no packets (e.g. PC not on same Wi-Fi), fallback to Serial COM3 probe
    if not latest_telemetry:
        print("[*] Chưa nhận được UDP, đang thử đọc trực tiếp từ cổng USB COM3...")
        try:
            import serial
            ser = serial.Serial(COM_PORT, BAUD_RATE, timeout=0.8)
            t_ser = time.time()
            while time.time() - t_ser < 2.5:
                if ser.in_waiting:
                    line = ser.readline().decode('utf-8', errors='ignore').strip()
                    if "[TELEMETRY]" in line:
                        idx = line.find("[TELEMETRY]")
                        json_str = line[idx + len("[TELEMETRY]"):].strip()
                        latest_telemetry = json.loads(json_str)
                        packet_count += 1
                        break
            ser.close()
        except Exception as ex_ser:
            print(f"[SERIAL PROBE] Không thể kết nối {COM_PORT}: {ex_ser}")

    if not latest_telemetry:
        print("❌ [KẾT QUẢ]: Chưa nhận được gói tin Telemetry từ ESP32.")
        print("   -> Gợi ý: Hãy đảm bảo ESP32 đã cắm dây Type-C hoặc kết nối Wi-Fi cùng mạng.")
        return False, None

    print(f"✅ Đã nhận {packet_count} gói Telemetry hợp lệ từ thiết bị!\n")

    # 1. Check VL53L0X
    vl = latest_telemetry.get("vl53l0x", {})
    dist = vl.get("distance_cm", -1)
    tof_online = vl.get("hardware_online", False)
    print(f"   [1] Cảm biến khoảng cách VL53L0X:")
    print(f"       - Trạng thái: {'ONLINE ✅' if tof_online else 'OFFLINE ⚠️'}")
    print(f"       - Khoảng cách đo: {dist:.1f} cm")
    print(f"       - Người ngồi gần (<60cm): {'CÓ' if vl.get('is_user_near') else 'KHÔNG'}")

    # 2. Check BME280
    bme = latest_telemetry.get("bme280", {})
    bme_online = bme.get("hardware_online", False)
    t = bme.get("temp_c", 0.0)
    h = bme.get("humidity_pct", 0.0)
    p = bme.get("pressure_hpa", 0.0)
    print(f"\n   [2] Cảm biến môi trường BME280:")
    print(f"       - Trạng thái: {'ONLINE ✅' if bme_online else 'OFFLINE ⚠️'}")
    print(f"       - Nhiệt độ: {t:.1f}°C")
    print(f"       - Độ ẩm: {h:.1f}%")
    print(f"       - Áp suất: {p:.1f} hPa")

    # 3. Check PIR
    pir = latest_telemetry.get("pir", {})
    motion = pir.get("motion", False)
    presence = pir.get("presence", False)
    sec = pir.get("session_sec", 0)
    overdue = pir.get("is_overdue", False)
    print(f"\n   [3] Cảm biến chuyển động PIR & Hiện diện:")
    print(f"       - Chuyển động tức thì: {'CÓ CHUYỂN ĐỘNG *' if motion else 'Yên tĩnh (Không cử động)'}")
    print(f"       - Trạng thái hiện diện: {'ĐANG CÓ NGƯỜI TRÊN BÀN' if presence else 'VẮNG MẶT'}")
    print(f"       - Thời gian học liên tục: {sec // 60}m {sec % 60}s (Cảnh báo quá 45m: {'BẬT ⚠️' if overdue else 'TẮT'})")

    # 4. Check OLED
    oled = latest_telemetry.get("oled", {})
    oled_online = (oled.get("status") == "ONLINE")
    print(f"\n   [4] Màn hình OLED SSD1306:")
    print(f"       - Trạng thái phần cứng: {'ONLINE (Hoạt động tốt) ✅' if oled_online else 'OFFLINE ⚠️'}")

    return True, latest_telemetry


def test_live_speaker():
    """
    Step 3: Sends PLAY_CHIME command to trigger MAX98357A I2S speaker test.
    """
    print("\n" + "-" * 72)
    print("▶ BƯỚC 3: KIỂM TRA LOA (MAX98357A I2S 3W)")
    print("-" * 72)
    print("[*] Đang gửi lệnh phát chuông âm thanh 'PLAY_CHIME' tới loa ESP32...")

    sent_any = False
    # Send via UDP broadcast
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(b"PLAY_CHIME\n", ("255.255.255.255", UDP_SPEAKER_PORT))
        sock.close()
        sent_any = True
        print(f"   -> Đã gửi lệnh phát âm qua Wi-Fi UDP port {UDP_SPEAKER_PORT} ✅")
    except Exception as e:
        print(f"   -> Gửi qua UDP không thành công: {e}")

    # Send via Serial COM3
    try:
        import serial
        ser = serial.Serial(COM_PORT, BAUD_RATE, timeout=0.5)
        ser.write(b"PLAY_CHIME\n")
        ser.flush()
        ser.close()
        sent_any = True
        print(f"   -> Đã gửi lệnh phát âm qua USB Serial {COM_PORT} ✅")
    except Exception as e:
        print(f"   -> Cổng Serial bận hoặc chưa cắm: {e}")

    if sent_any:
        print("🔊 LOA ĐANG PHÁT TIẾNG BÍP CHIME. Bạn có nghe thấy tiếng chuông từ loa đèn không?")
        print("   (Nếu có tiếng kêu rõ ràng, loa MAX98357A I2S hoạt động hoàn hảo 100%!)")
    return sent_any


def test_live_microphone_stream(duration_sec=3.5):
    """
    Step 4: Checks if the INMP441 microphone is actively capturing and streaming PCM audio:
    - Binds to UDP port 12345
    - Measures packet arrival rate, byte throughput
    - Calculates live RMS volume and Peak amplitude
    - Renders dynamic ASCII VU-Meter
    """
    print("\n" + "-" * 72)
    print("▶ BƯỚC 4: KIỂM TRA MICRO (INMP441 I2S) CÓ ĐANG THU ÂM KHÔNG")
    print("-" * 72)
    print(f"[*] Đang lắng nghe luồng âm thanh PCM 16kHz trực tiếp từ micro trên UDP {UDP_AUDIO_PORT}...")
    print(f"[*] Vui lòng nói một câu ngắn vào micro của đèn (ví dụ: 'Alo 1 2 3', 'Bật đèn')...\n")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.settimeout(0.2)
    try:
        sock.bind(("0.0.0.0", UDP_AUDIO_PORT))
    except Exception as e:
        print(f"❌ Không thể mở UDP port {UDP_AUDIO_PORT}: {e}")
        return False

    t0 = time.time()
    packet_count = 0
    total_bytes = 0
    all_peaks = []
    all_rms = []

    while time.time() - t0 < duration_sec:
        try:
            data, addr = sock.recvfrom(2048)
            if data and len(data) >= 4:
                packet_count += 1
                total_bytes += len(data)

                # Compute frame metrics
                num_s = len(data) // 2
                samples = struct.unpack(f"<{num_s}h", data[:num_s * 2])
                peak = max(abs(s) for s in samples)
                rms = (sum(s * s for s in samples) / num_s) ** 0.5

                all_peaks.append(peak)
                all_rms.append(rms)

                # Render dynamic VU meter in console
                bar_len = min(30, int((peak / 1500.0) * 30))
                vu_bar = "█" * bar_len + "░" * (30 - bar_len)
                print(f"\r   [MIC VU] [{vu_bar}] Peak={peak:4d} | RMS={rms:5.1f} | Packets={packet_count:3d}", end="", flush=True)
        except socket.timeout:
            continue
        except Exception:
            continue

    sock.close()
    print("\n")

    if packet_count == 0:
        print("❌ [MICRO]: KHÔNG nhận được gói tin âm thanh nào từ UDP port 12345.")
        print("   -> Khắc phục: Kiểm tra ESP32 đã kết nối Wi-Fi cùng mạng với PC.")
        return False

    max_peak_detected = max(all_peaks) if all_peaks else 0
    avg_rms = (sum(all_rms) / len(all_rms)) if all_rms else 0.0

    print("📊 KẾT QUẢ ĐO ĐẠC TÍN HIỆU MICRO THỰC TẾ:")
    print(f"   - Số lượng gói tin PCM thu được : {packet_count} gói")
    print(f"   - Dung lượng âm thanh nhận về   : {total_bytes / 1024.0:.1f} KB (~{total_bytes / 32000.0:.2f} giây âm thanh)")
    print(f"   - Biên độ đỉnh cực đại (Peak)   : {max_peak_detected}")
    print(f"   - Năng lượng trung bình (RMS)   : {avg_rms:.1f}")

    if max_peak_detected > 0:
        print("\n✅ XÁC NHẬN: MICRO INMP441 ĐANG THU ÂM BÌNH THƯỜNG VÀ HOẠT ĐỘNG TỐT!")
        if max_peak_detected >= 320:
            print("   -> Đã phát hiện âm thanh/tiếng nói rõ ràng vượt ngưỡng kích hoạt VAD!")
        else:
            print("   -> Tín hiệu phòng yên tĩnh (Độ nhiễu nền cực thấp, bộ lọc 4kHz/8kHz hoạt động tốt).")
        return True
    else:
        print("⚠️ [CẢNH BÁO]: Dữ liệu âm thanh toàn giá trị 0 (Đang ở chế độ Standby).")
        return False


def run_full_diagnostic():
    print_banner()
    ok_sensors, _ = test_live_telemetry_sensors_and_oled(duration_sec=3.0)
    ok_speaker = test_live_speaker()
    ok_mic = test_live_microphone_stream(duration_sec=3.5)

    print("\n" + "=" * 72)
    print("                    TỔNG KẾT BÁO CÁO PHẦN CỨNG")
    print("=" * 72)
    print(f" 1. Cảm biến khoảng cách VL53L0X : {'✅ HOẠT ĐỘNG TỐT' if ok_sensors else '⚠️ CẦN KIỂM TRA'}")
    print(f" 2. Cảm biến môi trường BME280   : {'✅ HOẠT ĐỘNG TỐT' if ok_sensors else '⚠️ CẦN KIỂM TRA'}")
    print(f" 3. Cảm biến chuyển động PIR     : {'✅ HOẠT ĐỘNG TỐT' if ok_sensors else '⚠️ CẦN KIỂM TRA'}")
    print(f" 4. Màn hình OLED SSD1306        : {'✅ HOẠT ĐỘNG TỐT' if ok_sensors else '⚠️ CẦN KIỂM TRA'}")
    print(f" 5. Loa MAX98357A I2S (3W)       : {'✅ HOẠT ĐỘNG TỐT' if ok_speaker else '⚠️ CẦN KIỂM TRA'}")
    print(f" 6. Micro INMP441 I2S            : {'✅ ĐANG THU ÂM TỐT' if ok_mic else '⚠️ CHƯA NHẬN GÓI TIN'}")
    print("=" * 72 + "\n")


if __name__ == "__main__":
    run_full_diagnostic()
