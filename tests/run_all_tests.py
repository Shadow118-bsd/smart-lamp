"""
======================================================================================
  SMART DESK LAMP - MASTER TEST RUNNER & VERIFICATION REPORT
  Executes all unit tests and logic verification suites for:
   [1] 3 Cảm biến (VL53L0X, BME280, PIR & Hysteresis Fusion Engine)
   [2] Màn hình OLED SSD1306 (Giao diện, Toast, Menu, Throttling bus)
   [3] Loa MAX98357A I2S (Khởi tạo, Play tone, Boot voice, Handshake)
   [4] Micro INMP441 I2S (Khử nhiễu PWM 4kHz & 8kHz, LPF, Median, VAD)
   [5] Module 3 Chiếu sáng (Gamma 2.2, Ben Buxton FSM Rotary, NVS Memory)
======================================================================================
"""

import sys
import os
import unittest
import time

# Fix Windows console UTF-8 output encoding
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

# Ensure tests/ directory is on Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def run_test_module(module_name: str, display_title: str):
    print("\n" + "=" * 76)
    print(f" ▶ CHẠY TEST SUITE: {display_title}")
    print("=" * 76)

    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName(module_name)
    runner = unittest.TextTestRunner(verbosity=2)

    start_t = time.time()
    result = runner.run(suite)
    elapsed = time.time() - start_t

    return {
        "title": display_title,
        "module": module_name,
        "total": result.testsRun,
        "passed": result.testsRun - len(result.failures) - len(result.errors),
        "failures": len(result.failures),
        "errors": len(result.errors),
        "time": elapsed
    }


def main():
    print("*" * 76)
    print("      SMART DESK LAMP — HỆ THỐNG KIỂM THỬ TỰ ĐỘNG TOÀN DIỆN")
    print("*" * 76)

    test_modules = [
        ("test_sensors_module2", "1. Bộ 3 Cảm Biến: VL53L0X, BME280, PIR Motion & Hiện Diện"),
        ("test_oled_display",    "2. Màn Hình OLED SSD1306: Giao Diện, Toast & Throttling Bus"),
        ("test_speaker_audio",   "3. Loa MAX98357A I2S: Bộ Tổng Hợp Âm Thanh & Stream Buffer"),
        ("test_microphone_audio","4. Micro INMP441 I2S: Bộ Lọc Triệt Nhiễu PWM & VAD Giọng Nói"),
        ("test_lighting_module3","5. Module Chiếu Sáng: Gamma 2.2, FSM Rotary & Bộ Nhớ NVS"),
        ("test_power_module3",   "6. Quản Lý Nguồn Pin: INA219, Coulomb Counter & UVLO"),
        ("test_web_server",      "7. Máy Chủ Web: HTML5 UI, REST API, CORS & Điều Khiển Đèn"),
        ("test_captive_portal",  "8. Captive Portal & Mã QR: Cấu Hình Wi-Fi & DNS Redirection"),
        ("test_offline_reflex",  "9. Phản Xạ C++ Nội Tại: Cảnh Báo Tư Thế & Thích Ứng Mất Mạng"),
        ("test_lan_discovery",   "10. Đóng Gói Local Server & Nhận Diện Tự Động Trong Mạng LAN"),
        ("test_system_integration_guards", "11. Chống Xung Đột Chân GPIO, Bus I2C, Ngoại Vi & Nhiễu Chéo"),
        ("test_esp32_memory_budget",       "12. Ngân Sách Bộ Nhớ ESP32-S3 SuperMini (4MB Flash / 320KB RAM)"),
        ("test_bug_regression_guards",     "13. Hồi Quy 9 Nhóm Lỗi Thực Tế & Khóa Logic Chuẩn (BUG-01..09)"),
        ("test_alexa_single_mic_voice",    "14. Mic Đơn INMP441, Stream Loa & Cảnh Báo Mất Wi-Fi Kiểu Alexa"),
    ]

    summaries = []
    for mod_name, title in test_modules:
        s = run_test_module(mod_name, title)
        summaries.append(s)

    # Print Summary Table
    print("\n" + "=" * 76)
    print("                     BẢNG TỔNG KẾT KẾT QUẢ KIỂM THỬ")
    print("=" * 76)
    print(f"{'Hạng mục kiểm thử':<50} | {'Passed':<8} | {'Status':<10}")
    print("-" * 76)

    all_passed = True
    total_tests = 0
    total_passed = 0

    for s in summaries:
        total_tests += s["total"]
        total_passed += s["passed"]
        is_ok = (s["failures"] == 0 and s["errors"] == 0)
        status_str = "PASSED ✅" if is_ok else "FAILED ❌"
        if not is_ok:
            all_passed = False
        print(f"{s['title'][:48]:<50} | {s['passed']}/{s['total']:<6} | {status_str:<10}")

    print("-" * 76)
    print(f"TỔNG CỘNG: {total_passed}/{total_tests} test cases passed ({total_passed/total_tests*100:.1f}%)")
    print(f"KẾT LUẬN TOÀN HỆ THỐNG: {'TẤT CẢ LOGIC HOẠT ĐỘNG HOÀN HẢO! 🏆' if all_passed else 'CẦN KIỂM TRA LẠI TEST CASE LỖI ⚠️'}")
    print("=" * 76 + "\n")

    if not all_passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
