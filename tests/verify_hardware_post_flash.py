"""
======================================================================================
  SMART DESK LAMP — POST-FLASH LIVE PHYSICAL HARDWARE & SENSOR VERIFIER
  Tự động chạy ngay sau mỗi lần nạp code (python upload.py) để xác nhận toàn bộ
  mạch vật lý và cảm biến trên ESP32-S3 vẫn hoạt động bình thường:
    [1] Hệ thống ổn định: Không Crash / Watchdog Reset / Lỗi I2C Error 263
    [2] Cảm biến khoảng cách VL53L0X (0x29): Online + Khoảng cách hợp lệ (1..125cm)
    [3] Cảm biến môi trường BME280 (0x76/0x77): Online + Nhiệt độ / Độ ẩm / Áp suất hợp lệ
    [4] Cảm biến chuyển động PIR (GPIO 7): Báo trạng thái motion / presence / session_sec
    [5] Cảm biến nguồn INA219 (0x40..0x4F): Báo điện áp / dòng / % pin (hoặc Fallback USB-C)
    [6] Màn hình OLED SSD1306 (0x3C): Online + Chụp 3 khung hình thực tế không lệch/trắng màn
    [7] Nhịp chạy chính (loop + [LAMP_NET]): Không bị treo vòng lặp
    [*] Loa & Micro: Chỉ kiểm tra cờ khởi tạo driver (Người dùng tự nghe/test thực tế)
======================================================================================
"""

import argparse
import json
import os
import sys
import time

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


CRASH_KEYWORDS = (
    "Guru Meditation",
    "TG0WDT_SYS_RST",
    "IllegalInstruction",
    "LoadProhibited",
    "StoreProhibited",
    "assert failed",
    "Backtrace:",
)


def open_serial_no_reset(port: str, baud: int):
    """Mở cổng USB-CDC ESP32-S3 an toàn, không làm reset chip khi đọc Serial."""
    import serial

    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.25
    ser.write_timeout = 1.0
    ser.dtr = False
    ser.rts = False
    ser.open()
    # Bật DTR (giữ RTS=False) để ESP32-S3 HWCDC đẩy luồng Serial lên PC mà không reset chip
    ser.dtr = True
    ser.rts = False
    time.sleep(0.15)
    ser.reset_input_buffer()
    return ser


def capture_oled_frames(ser, num_frames: int = 3, interval: float = 0.2):
    """Gửi lệnh [CAPTURE_OLED] lấy khung hình GDDRAM 1024-byte thực tế từ ESP32-S3."""
    results = []
    for _ in range(num_frames):
        ser.reset_input_buffer()
        ser.write(b"\n[CAPTURE_OLED]\n")
        ser.flush()

        raw_frame = None
        t0 = time.time()
        while time.time() - t0 < 2.0:
            line = ser.readline().decode("utf-8", errors="ignore").strip()
            if "[OLED_FRAME_START:1024]" in line:
                buf = ser.read(1024)
                if len(buf) == 1024:
                    raw_frame = buf
                break

        if raw_frame:
            lit_pixels = sum(bin(b).count("1") for b in raw_frame)
            fill_pct = (lit_pixels / 8192.0) * 100.0
            page7_bytes = raw_frame[7 * 128 : 8 * 128]
            page7_lit = sum(bin(b).count("1") for b in page7_bytes)
            bar_width = sum(1 for b in page7_bytes[:96] if b & 0x7E)
            results.append({
                "ok": (5.0 <= fill_pct <= 45.0) and (page7_lit > 0),
                "lit_pixels": lit_pixels,
                "fill_pct": fill_pct,
                "page7_lit": page7_lit,
                "bar_width": bar_width,
            })
        else:
            results.append({"ok": False, "error": "TIMEOUT"})

        time.sleep(interval)

    return results


def verify_board(port: str = "COM3", baud: int = 115200, listen_sec: float = 4.0) -> bool:
    print("=" * 76)
    print("   🩺 SMART DESK LAMP — KIỂM TRA PHẦN CỨNG & CẢM BIẾN SAU KHI NẠP CODE")
    print("=" * 76)
    print(f"[*] Kết nối tới ESP32-S3 trên {port} ({baud} baud) — Đang lắng nghe {listen_sec:.1f}s...")

    try:
        ser = open_serial_no_reset(port, baud)
    except Exception as e:
        print(f"❌ KHÔNG THỂ MỞ CỔNG {port}: {e}")
        print("   -> Hãy kiểm tra cáp USB Type-C hoặc đóng Serial Monitor đang chiếm cổng.")
        return False

    sensor_packets = []
    battery_packets = []
    net_heartbeats = 0
    crash_lines = []
    i2c_error_lines = []

    t0 = time.time()
    while time.time() - t0 < listen_sec:
        try:
            raw_line = ser.readline()
            if not raw_line:
                continue
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if not line:
                continue

            if any(k in line for k in CRASH_KEYWORDS):
                crash_lines.append(line)
            if "i2cRead returned Error" in line or "Error 263" in line:
                i2c_error_lines.append(line)
            if "[LAMP_NET]" in line:
                net_heartbeats += 1

            if "[TELEMETRY]" in line:
                idx = line.find("[TELEMETRY]")
                json_str = line[idx + len("[TELEMETRY]") :].strip()
                try:
                    payload = json.loads(json_str)
                    ptype = payload.get("type", "")
                    if ptype == "BATTERY_TELEMETRY" or ("battery" in payload and "vl53l0x" not in payload):
                        battery_packets.append(payload)
                    elif "vl53l0x" in payload or ptype == "SENSOR_TELEMETRY":
                        sensor_packets.append(payload)
                except json.JSONDecodeError:
                    pass
        except Exception:
            continue

    # Chụp 3 khung hình OLED thực tế từ RAM
    print("[*] Đang kiểm tra khung hình OLED SSD1306 thực tế (3 frames)...")
    oled_frames = capture_oled_frames(ser, num_frames=3, interval=0.2)
    ser.close()

    # =========================================================================
    # ĐÁNH GIÁ TỪNG THIẾT BỊ VẬT LÝ
    # =========================================================================
    checks = []

    # 1. Độ ổn định hệ thống (No crash, no I2C timeout)
    sys_ok = (len(crash_lines) == 0) and (len(i2c_error_lines) == 0) and (len(sensor_packets) >= 2)
    sys_detail = (
        f"{len(sensor_packets)} gói telemetry, {net_heartbeats} nhịp [LAMP_NET], 0 lỗi crash/I2C"
        if sys_ok
        else f"Telemetry={len(sensor_packets)}, Crash={len(crash_lines)}, I2C_Err={len(i2c_error_lines)}"
    )
    checks.append(("1. Ổn định ESP32-S3 & Bus I2C", sys_ok, sys_detail))

    latest_s = sensor_packets[-1] if sensor_packets else {}
    latest_b = battery_packets[-1] if battery_packets else {}

    # 2. VL53L0X (Khoảng cách)
    vl = latest_s.get("vl53l0x", {})
    vl_online = bool(vl.get("hardware_online", False))
    vl_dist = float(vl.get("distance_cm", -1.0)) if vl else -1.0
    vl_ok = vl_online and (1.0 <= vl_dist <= 125.0)
    checks.append((
        "2. Cảm biến VL53L0X (ToF 0x29)",
        vl_ok,
        f"ONLINE, Dist = {vl_dist:.1f} cm" if vl_ok else f"online={vl_online}, dist={vl_dist:.1f} cm",
    ))

    # 3. BME280 (Nhiệt độ, Độ ẩm, Áp suất)
    bme = latest_s.get("bme280", {})
    bme_online = bool(bme.get("hardware_online", False))
    temp_c = float(bme.get("temp_c", -99.0)) if bme else -99.0
    hum_pct = float(bme.get("humidity_pct", -1.0)) if bme else -1.0
    press_hpa = float(bme.get("pressure_hpa", -1.0)) if bme else -1.0
    bme_ok = (
        bme_online
        and (5.0 <= temp_c <= 60.0)
        and (5.0 <= hum_pct <= 100.0)
        and (800.0 <= press_hpa <= 1100.0)
    )
    checks.append((
        "3. Cảm biến BME280 (Môi trường)",
        bme_ok,
        f"ONLINE, T={temp_c:.1f}°C, H={hum_pct:.1f}%, P={press_hpa:.1f}hPa"
        if bme_ok
        else f"online={bme_online}, T={temp_c:.1f}°C, H={hum_pct:.1f}%, P={press_hpa:.1f}hPa",
    ))

    # 4. PIR (Chuyển động & Hiện diện)
    pir = latest_s.get("pir", {})
    pir_ok = isinstance(pir, dict) and ("motion" in pir) and ("presence" in pir) and ("session_sec" in pir)
    checks.append((
        "4. Cảm biến PIR (GPIO 7)",
        pir_ok,
        f"motion={pir.get('motion')}, presence={pir.get('presence')}, session={pir.get('session_sec')}s"
        if pir_ok
        else "Không nhận được dữ liệu PIR trong telemetry",
    ))

    # 5. INA219 (Nguồn & Pin)
    bat = latest_b.get("battery", {})
    bat_has_pkt = bool(bat)
    bat_online = bool(bat.get("hardware_online", False))
    bat_v = float(bat.get("voltage_v", 0.0)) if bat else 0.0
    bat_i = float(bat.get("current_ma", 0.0)) if bat else 0.0
    bat_pct = int(bat.get("percent", -1)) if bat else -1
    bat_src = bat.get("power_source", "UNKNOWN")
    # Nếu INA219 online thì điện áp phải hợp lý 3.0V..6.0V; nếu chưa gắn mạch pin (Fallback USB-C) vẫn pass nếu gói tin hợp lệ
    bat_ok = bat_has_pkt and ((not bat_online) or (3.0 <= bat_v <= 6.0))
    bat_detail = (
        f"ONLINE ({bat_src}): {bat_v:.2f}V, {bat_i:.1f}mA, {bat_pct}%"
        if bat_online
        else (f"Fallback USB-C (INA219 chưa gắn/offline), {bat_src}, {bat_pct}%" if bat_has_pkt else "Chưa nhận gói BATTERY_TELEMETRY")
    )
    checks.append(("5. Quản lý nguồn INA219", bat_ok, bat_detail))

    # 6. OLED SSD1306 (Online + Framebuffer thực tế)
    oled_stat = latest_s.get("oled", {}).get("status", "UNKNOWN")
    oled_frames_ok = sum(1 for f in oled_frames if f.get("ok"))
    oled_ok = (oled_stat == "ONLINE") and (oled_frames_ok == len(oled_frames))
    if oled_frames and "fill_pct" in oled_frames[0]:
        ratios = ", ".join(f"{f.get('fill_pct', 0):.1f}%" for f in oled_frames if "fill_pct" in f)
        oled_detail = f"{oled_stat}, {oled_frames_ok}/{len(oled_frames)} frames sạch (lit: {ratios}, bar={oled_frames[0].get('bar_width')}px)"
    else:
        oled_detail = f"status={oled_stat}, frames_ok={oled_frames_ok}/{len(oled_frames)}"
    checks.append(("6. Màn hình OLED SSD1306 (0x3C)", oled_ok, oled_detail))

    # 7. Thông tin Driver Loa & Mic (Không tự phát âm — người dùng tự test)
    spk_online = latest_s.get("speaker_online", latest_s.get("audio", {}).get("speaker_online", None))
    mic_online = latest_s.get("mic_online", latest_s.get("audio", {}).get("mic_online", None))

    # In bảng kết quả
    print("\n" + "=" * 76)
    print("               BẢNG KẾT QUẢ KIỂM TRA PHẦN CỨNG THỰC TẾ")
    print("=" * 76)
    all_passed = True
    for name, ok, detail in checks:
        icon = "PASS ✅" if ok else "FAIL ❌"
        if not ok:
            all_passed = False
        print(f" {name:<32} | {icon:<8} | {detail}")

    print("-" * 76)
    print(f" [*] Driver Loa / Mic (Bạn tự test): speaker_online={spk_online}, mic_online={mic_online}")
    if crash_lines:
        print(f" ⚠️ Phát hiện dòng Crash: {crash_lines[0]}")
    if i2c_error_lines:
        print(f" ⚠️ Phát hiện lỗi I2C: {i2c_error_lines[0]}")
    print("=" * 76)
    if all_passed:
        print(" 🏆 KẾT LUẬN: TOÀN BỘ CẢM BIẾN & MÀN HÌNH OLED HOẠT ĐỘNG BÌNH THƯỜNG 100%!")
    else:
        print(" ⚠️ KẾT LUẬN: PHÁT HIỆN BẤT THƯỜNG PHẦN CỨNG/CẢM BIẾN — CẦN KIỂM TRA NGAY!")
    print("=" * 76 + "\n")

    return all_passed


def main():
    parser = argparse.ArgumentParser(description="Post-Flash Live Physical Hardware & Sensor Verifier")
    parser.add_argument("--port", default="COM3", help="Serial COM port (default: COM3)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default: 115200)")
    parser.add_argument("--listen", type=float, default=4.0, help="Telemetry listen duration in seconds (default: 4.0)")
    args = parser.parse_args()

    ok = verify_board(port=args.port, baud=args.baud, listen_sec=args.listen)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
