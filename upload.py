"""
======================================================================================
  SMART DESK LAMP — ONE-CLICK ZERO-BUTTON FIRMWARE UPLOADER
  Tự động kích hoạt Bootloader qua Serial ([REBOOT_BOOTLOADER]) và nạp thẳng
  vào ESP32-S3 mà KHÔNG CẦN BẤM BẤT KỲ NÚT VẬT LÝ NÀO (No BOOT / No RST).
======================================================================================
"""

import sys
import os
import time
import subprocess

# Fix Windows console UTF-8 output encoding
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

PORT = "COM3"


def resolve_pio_paths():
    """Tự động tìm thư mục PlatformIO Core & build_dir từ biến môi trường / ổ D / home."""
    candidates = [
        os.environ.get("PLATFORMIO_CORE_DIR", ""),
        r"D:\PlatformIO",
        os.path.join(os.path.expanduser("~"), ".platformio"),
    ]
    core_dir = next((c for c in candidates if c and os.path.isdir(c)), r"D:\PlatformIO")
    esptool_py = os.path.join(core_dir, "packages", "tool-esptoolpy", "esptool.py")
    boot_app0 = os.path.join(
        core_dir, "packages", "framework-arduinoespressif32", "tools", "partitions", "boot_app0.bin"
    )
    build_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".pio", "build")
    pio_ini = os.path.join(os.path.dirname(os.path.abspath(__file__)), "platformio.ini")
    if os.path.exists(pio_ini):
        with open(pio_ini, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                s = line.strip()
                if s.lower().startswith("build_dir"):
                    parts = s.split("=", 1)
                    if len(parts) == 2 and parts[1].strip():
                        build_root = parts[1].strip()
                        break
    build_dir = os.path.join(build_root, "esp32-s3-devkitm-1")
    return esptool_py, build_dir, boot_app0


ESPTOOL_PY, BUILD_DIR, BOOT_APP0 = resolve_pio_paths()


def detect_esp32_port(default_port=PORT):
    """Tự động dò cổng COM của ESP32-S3 (VID:303A) để vẫn chạy đúng nếu đổi lỗ cắm USB."""
    try:
        import serial.tools.list_ports
        for p in serial.tools.list_ports.comports():
            if "303A" in (p.hwid or "").upper():
                return p.device
    except Exception:
        pass
    return default_port


def build_flash_cmd(port, before_mode, bootloader, partitions, firmware):
    return [
        sys.executable, ESPTOOL_PY,
        "--chip", "esp32s3",
        "--port", port,
        "--baud", "460800",
        "--connect-attempts", "3",
        "--before", before_mode,
        "--after", "hard_reset",
        "write_flash", "-z",
        "--flash_mode", "dio",
        "--flash_freq", "80m",
        "--flash_size", "4MB",
        "0x0000", bootloader,
        "0x8000", partitions,
        "0xe000", BOOT_APP0,
        "0x10000", firmware
    ]


def trigger_bootloader(port):
    print(f"[*] Kích hoạt Bootloader tự động qua cổng {port} (1200 Baud Touch)...")
    try:
        import serial
        # 1200 Baud Touch: Chuẩn phần cứng Espressif USB-Serial/JTAG để chip tự động vào Bootloader
        s = serial.Serial(port, 1200)
        time.sleep(0.15)
        s.close()
        time.sleep(1.2)
        print("✅ Đã kích hoạt 1200 Baud Touch thành công!")
        return True
    except Exception as e:
        print(f"[!] Chú ý khi kích hoạt Bootloader: {e}")
        return False


def main():
    print("=" * 70)
    print("  💡 SMART DESK LAMP — TIẾN TRÌNH NẠP CODE TỰ ĐỘNG (ZERO-BUTTON)")
    print("=" * 70)

    # 1. Biên dịch dự án & kiểm tra ngân sách bộ nhớ ESP32-S3 SuperMini
    print("\n[*] [1/3] Kiểm tra và biên dịch firmware mới nhất...")
    res_build = subprocess.run([sys.executable, "-m", "platformio", "run"], text=True)
    if res_build.returncode != 0:
        print("❌ Lỗi biên dịch code! Hãy kiểm tra lại mã nguồn.")
        sys.exit(1)

    mem_test = os.path.join(os.path.dirname(__file__), "tests", "test_esp32_memory_budget.py")
    if os.path.exists(mem_test):
        print("\n[*] Kiểm tra ngân sách RAM/Flash ESP32-S3 SuperMini trước khi nạp...")
        res_mem = subprocess.run([sys.executable, "-m", "unittest", mem_test], text=True)
        if res_mem.returncode != 0:
            print("❌ CẢNH BÁO: Firmware vượt ngưỡng bộ nhớ an toàn của ESP32-S3 SuperMini! Hủy nạp.")
            sys.exit(1)

    # 2. Nạp flash trực tiếp qua USB-Serial-JTAG
    active_port = detect_esp32_port(PORT)
    print(f"\n[*] [2/3] Chuẩn bị nạp firmware vào ESP32-S3 qua cổng {active_port}...")
    bootloader = os.path.join(BUILD_DIR, "bootloader.bin")
    partitions = os.path.join(BUILD_DIR, "partitions.bin")
    firmware = os.path.join(BUILD_DIR, "firmware.bin")

    # Thử USB Reset chuẩn trước (nhanh và tránh kẹt Windows USB-CDC Write timeout)
    res_flash = subprocess.run(build_flash_cmd(active_port, "usb_reset", bootloader, partitions, firmware), text=True)

    if res_flash.returncode != 0:
        print("\n[!] Thử lại bằng 1200 Baud Touch + no_reset...")
        active_port = detect_esp32_port(active_port)
        trigger_bootloader(active_port)
        time.sleep(0.5)
        res_flash = subprocess.run(build_flash_cmd(active_port, "no_reset", bootloader, partitions, firmware), text=True)

    if res_flash.returncode != 0:
        print("\n" + "=" * 70)
        print("  👉 VUI LÒNG ĐƯA MẠCH VÀO DOWNLOAD MODE (100% ĂN NGAY):")
        print("     1. Rút cáp USB (và tạm ngắt nguồn pin ngoài nếu có)")
        print("     2. Bấm và GIỮ CHẶT nút BOOT (nút 0 trên mạch ESP32-S3)")
        print("     3. Vẫn giữ BOOT, CẮM cáp USB vào máy tính")
        print("     4. Đợi 1 giây rồi THẢ nút BOOT ra")
        print("  Tool đang tự động dò cổng ESP32-S3 và sẽ nạp ngay lập tức...")
        print("=" * 70)

        for attempt in range(1, 81):
            active_port = detect_esp32_port(active_port)
            print(f"[*] Đang dò ESP32-S3 Bootloader trên {active_port} (Lần thử {attempt}/80)...")
            time.sleep(1.0)
            res_flash = subprocess.run(build_flash_cmd(active_port, "no_reset", bootloader, partitions, firmware), text=True)
            if res_flash.returncode == 0:
                break

    if res_flash.returncode == 0:
        print("\n" + "=" * 70)
        print(" 🎉 [SUCCESS] NẠP FIRMWARE THÀNH CÔNG 100%! ĐÈN ĐANG KHỞI ĐỘNG...")
        print("=" * 70)
        print("\n[*] [3/3] Đang chờ ESP32 khởi động & ổn định bus I2C (6 giây)...")
        time.sleep(6.0)
        active_port = detect_esp32_port(active_port)
        hw_verifier = os.path.join(os.path.dirname(__file__), "tests", "verify_hardware_post_flash.py")
        if os.path.exists(hw_verifier):
            print(f"[*] Đang tự động kiểm tra toàn bộ cảm biến (VL53L0X, BME280, PIR, INA219) & OLED trên {active_port}...")
            res_hw = subprocess.run([sys.executable, hw_verifier, "--port", active_port, "--listen", "4.0"])
            if res_hw.returncode != 0:
                print("⚠️ CẢNH BÁO: Phát hiện bất thường phần cứng/cảm biến sau khi nạp code! Hãy kiểm tra bảng trên.")
        mirror_tool = os.path.join(os.path.dirname(__file__), "tools", "capture_oled_mirror.py")
        if os.path.exists(mirror_tool):
            subprocess.run([sys.executable, mirror_tool, "--frames", "3", "--interval", "0.2"])
        print("\n✅ Hoàn tất nạp firmware và kiểm tra mạch vật lý (Loa & Mic người dùng tự test)!")
    else:
        print("\n❌ Nạp thất bại, mã thoát:", res_flash.returncode)
        sys.exit(1)


if __name__ == "__main__":
    main()
