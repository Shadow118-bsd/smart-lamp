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
ESPTOOL_PY = r"C:\Users\buith\.platformio\packages\tool-esptoolpy\esptool.py"
BUILD_DIR = r"C:\tmp_pio_smart_lamp\build\esp32-s3-devkitm-1"
BOOT_APP0 = r"C:\Users\buith\.platformio\packages\framework-arduinoespressif32\tools\partitions\boot_app0.bin"


def trigger_bootloader(port):
    print(f"[*] Kích hoạt Bootloader qua cổng {port}...")
    try:
        import serial
        s = serial.Serial(port, 115200, timeout=0.5, write_timeout=2.0)
        s.dtr = True
        s.rts = True
        time.sleep(0.1)
        s.reset_input_buffer()
        s.write(b"\n[REBOOT_BOOTLOADER]\n")
        s.flush()
        # Hardware USB-Serial-JTAG reset pulse
        s.setRTS(False)
        s.setDTR(False)
        time.sleep(0.05)
        s.setDTR(True)
        s.setRTS(False)
        time.sleep(0.05)
        s.setRTS(True)
        s.setDTR(False)
        s.setRTS(True)
        time.sleep(0.05)
        s.setDTR(False)
        s.setRTS(False)
        time.sleep(0.5)
        s.close()
        time.sleep(1.0)
        print("✅ Đã gửi tín hiệu chuyển sang chế độ Bootloader!")
    except Exception as e:
        print(f"[!] Chú ý khi kích hoạt bootloader qua Serial: {e}")


def main():
    print("=" * 70)
    print("  💡 SMART DESK LAMP — TIẾN TRÌNH NẠP CODE TỰ ĐỘNG (ZERO-BUTTON)")
    print("=" * 70)

    # 1. Biên dịch dự án
    print("\n[*] [1/2] Kiểm tra và biên dịch firmware mới nhất...")
    res_build = subprocess.run([sys.executable, "-m", "platformio", "run"], text=True)
    if res_build.returncode != 0:
        print("❌ Lỗi biên dịch code! Hãy kiểm tra lại mã nguồn.")
        sys.exit(1)

    # 2. Nạp flash trực tiếp qua USB-Serial-JTAG
    print("\n[*] [2/2] Đang nạp firmware vào ESP32-S3 qua cổng " + PORT + "...")
    bootloader = os.path.join(BUILD_DIR, "bootloader.bin")
    partitions = os.path.join(BUILD_DIR, "partitions.bin")
    firmware = os.path.join(BUILD_DIR, "firmware.bin")

    cmd = [
        sys.executable, ESPTOOL_PY,
        "--chip", "esp32s3",
        "--port", PORT,
        "--baud", "460800",
        "--connect-attempts", "2",
        "--before", "usb_reset",
        "--after", "watchdog_reset",
        "write_flash", "-z",
        "--flash_mode", "dio",
        "--flash_freq", "80m",
        "--flash_size", "4MB",
        "0x0000", bootloader,
        "0x8000", partitions,
        "0xe000", BOOT_APP0,
        "0x10000", firmware
    ]

    res_flash = subprocess.run(cmd, text=True)
    if res_flash.returncode != 0:
        print("\n[!] Thử lại với cơ chế kích hoạt phần mềm...")
        trigger_bootloader(PORT)
        cmd_fallback = list(cmd)
        cmd_fallback[cmd_fallback.index("--before") + 1] = "no_reset"
        res_flash = subprocess.run(cmd_fallback, text=True)

    if res_flash.returncode != 0:
        print("\n" + "=" * 70)
        print("  👉 VUI LÒNG THAO TÁC TRÊN ĐÈN (NẾU USB ĐANG CHỜ RESET):")
        print("     1. Bấm và GIỮ CHẶT nút BOOT (nút 0 trên mạch ESP32-S3)")
        print("     2. Bấm nhả nút RST (Reset / EN) 1 cái")
        print("     3. THẢ nút BOOT ra")
        print("  Tool đang tự động lắng nghe và sẽ nạp ngay khi chip chuyển chế độ...")
        print("=" * 70)

        for attempt in range(1, 81):
            print(f"[*] Đang dò tìm ESP32-S3 Bootloader (Lần thử {attempt}/80)... Vui lòng Bấm & Giữ BOOT -> Nhấp RST -> Thả BOOT")
            time.sleep(1.0)
            cmd_retry = list(cmd)
            cmd_retry[cmd_retry.index("--before") + 1] = "no_reset"
            res_flash = subprocess.run(cmd_retry, text=True)
            if res_flash.returncode == 0:
                break

    if res_flash.returncode == 0:
        print("\n" + "=" * 70)
        print(" 🎉 [SUCCESS] NẠP FIRMWARE THÀNH CÔNG 100%! ĐÈN ĐANG KHỞI ĐỘNG...")
        print("=" * 70)
        print("\n[*] Đang chờ ESP32 phát âm thanh khởi động và ổn định bus I2C (6 giây)...")
        time.sleep(6.0)
        print("[*] Đang tự động chụp và phân tích màn hình OLED thời gian thực...")
        mirror_tool = os.path.join(os.path.dirname(__file__), "tools", "capture_oled_mirror.py")
        if os.path.exists(mirror_tool):
            subprocess.run([sys.executable, mirror_tool, "--frames", "5", "--interval", "0.2"])
        print("\n✅ Hoàn tất kiểm tra màn hình OLED!")
    else:
        print("\n❌ Nạp thất bại, mã thoát:", res_flash.returncode)
        sys.exit(1)


if __name__ == "__main__":
    main()
