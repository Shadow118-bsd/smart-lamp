# SMART DESK LAMP — GOLDEN STABLE BASELINE SNAPSHOT (`2026-12-10`)

> **Mốc Git Local Chuẩn (Golden Tag):** `baseline-esp-stable-2026-12-10` *(chỉ lưu cục bộ — KHÔNG tự ý `git push`)*  
> Tài liệu chuẩn (Golden Reference) ghi lại toàn bộ mã nguồn ESP32-S3 và các khối logic đã được kiểm chứng chạy **ổn định thực tế** trên phần cứng **ESP32-S3 SuperMini (`COM3`)** để so sánh tức thì nếu sau này có bất kỳ lỗi nào tái xuất hiện.  
> Mọi bất biến (invariants) trong tài liệu này đều đã được tự động khóa bằng **Suite 13: [test_bug_regression_guards.py](tests/test_bug_regression_guards.py)** (`134/134 PASS` trên `python tests/run_all_tests.py`).

### Lệnh so sánh nhanh với mã ESP32 tiêu chuẩn này
```powershell
# Xem toàn bộ thay đổi trong code ESP32 so với bản tiêu chuẩn:
git diff baseline-esp-stable-2026-12-10 -- src/

# So sánh riêng 1 file (ví dụ cảm biến hoặc màn OLED):
git diff baseline-esp-stable-2026-12-10 -- src/sensors_manager.h
git diff baseline-esp-stable-2026-12-10 -- src/ui/oled_dashboard.h

# Xem thống kê file nào trong src/ đã bị thay đổi:
git diff --stat baseline-esp-stable-2026-12-10 -- src/
```

---

## 1. Chỉ Số Chuẩn Thực Tế Trên Phần Cứng (Live Golden Benchmark — `COM3`)

| Hạng mục kiểm tra | Giá trị chuẩn đo thực tế (`2026-12-10`) | Ngưỡng đạt |
| :--- | :--- | :--- |
| **Ổn định ESP32-S3 & Bus I2C** | `0 lỗi crash / 0 Watchdog / 0 I2C Error`, `38 gói telemetry / 4s` | `0 lỗi` |
| **VL53L0X (`0x29`, 20 Hz Non-Blocking)** | `ONLINE`, `st=11` (100% khung hợp lệ), `Dist = 5.0–6.5 cm`, `s_8190=0` | `st=11`, phản hồi `50–100 ms` |
| **BME280 (`0x76/0x77`)** | `ONLINE`, `T=34.2°C`, `H=50.9%`, `P=1008.3 hPa` | Hợp lý, không `NaN` |
| **PIR & Đồng hồ học (`GPIO 7`)** | `presence=True`, `session=601s..749s` (> 10–12.5 phút liên tục) | Không false reset |
| **Nguồn INA219 (`0x40..0x4F`)** | `ONLINE (DIRECT_DC)`, `5.13V`, `7.5–48.8 mA` | Không sụt áp |
| **Màn hình OLED SSD1306 (`0x3C`)** | `3/3 frames sạch`, `lit: 18.6%..18.9%`, `bar=96px`, nhãn ` 45'`, không cuộn/chớp đen | `5%..45%` lit, Page 7 `bar=96px` |
| **Wi-Fi AP+STA (`SmartLamp-AI` + LAN)** | `mode=3`, `sta_stat=3`, `IP=192.168.1.47`, `RSSI=-58 dBm`, SoftAP `192.168.4.1` | Vào web qua QR & LAN OK |
| **Ngân sách bộ nhớ ESP32-S3** | **RAM `26.3%`** (Static DRAM `42.3%`, `184.5 KB` Heap trống), **Flash `50.4%`** | DRAM `< 60%`, Flash `< 85%` |
| **Bộ kiểm thử tự động (Gate 1)** | **134/134 test cases PASSED (`100.0%`)** trên **13/13 suite** | `100% PASS` |

*(Ghi chú debug `[TOF_DEBUG]`: trên khối 12 byte `0x14..0x1F` của VL53L0X, `buf[6..7]` tương ứng cường độ tín hiệu phản xạ và `buf[8..9]` là nhiễu nền môi trường — hai giá trị này chỉ dùng in log chẩn đoán, bộ lọc chỉ căn cứ vào `range_status = (buf[0] & 0x78) >> 3 == 11` và `dist_mm = buf[10..11]`.)*

---

## 2. 9 Khối Logic Chuẩn & Ranh Giới Tuyệt Đối Không Vi Phạm

### Khối 1 — Trình Tự Khởi Động Sạch Nguồn & Giữ Màn Hình Chào (`BUG-02`, `BUG-04`)
- **File:** [src/main.cpp](src/main.cpp#L177-L293)
- **Logic chuẩn:**
  1. `setCpuFrequencyMhz(160)` → ổn định nguồn `400 ms` → 9 xung clock giải cứu bus I2C → `Wire.begin(8, 9, 100000)`.
  2. Đánh thức OLED sớm (`init_oled_display()`) và hiện ngay màn hình chào (`show_boot_voice_screen()`).
  3. Khởi tạo LED (`lighting.begin()`, giữ 0% OFF) → **phát xong toàn bộ âm thanh loa khởi động (`play_startup_chime()`, `play_boot_voice()`) TRƯỚC KHI bật Wi-Fi** → chờ nguồn yên `250 ms`.
  4. Bật Wi-Fi `WIFI_AP_STA` trên đường nguồn 3.3V phẳng lặng (`WiFi.persistent(false)`, `softAPConfig` trước `softAP`, chờ `150 ms`, `WIFI_POWER_8_5dBm`, `WIFI_PS_NONE`).
  5. Khởi tạo `sensors.begin()` + `power.begin()` → **giữ màn hình chào `1800 ms`** để cảm biến hội tụ trước khi vẽ dashboard chính.
- **Tuyệt đối không làm:** Khởi tạo Wi-Fi trước khi phát lời chào loa (xung dòng 3W làm hỏng RF PHY calibration khiến `SmartLamp-AI` mất sóng `0%`).

### Khối 2 — Nhường CPU Core 1 & Chống Watchdog Reset (`BUG-01`)
- **File:** [src/main.cpp](src/main.cpp#L295-L475)
- **Logic chuẩn:**
  - Cuối `void loop()` **BẮT BUỘC** có `vTaskDelay(pdMS_TO_TICKS(2))` để tác vụ `IDLE1` reset Task Watchdog Core 1 (`TG0WDT_SYS_RST`) và nhường CPU cho `mic_stream_task` (Core 1, Priority 1, `4 ms` yield).
  - Không gọi `WiFi.softAPgetStationNum()` trong `loop()` (~1000 Hz tranh chấp mutex Wi-Fi Core 0 làm chết DHCP).
  - Luôn đặt `WiFi.persistent(false)` trước mọi thao tác `WiFi.mode()` (tránh ghi SPI Flash gây `Interrupt wdt timeout on CPU1`).

### Khối 3 — SoftAP `SmartLamp-AI` Không Phá Sóng & Captive Portal Tự Định Tuyến (`BUG-02`, `BUG-03`)
- **File:** [src/network/captive_portal.h](src/network/captive_portal.h#L314-L414)
- **Logic chuẩn:**
  - `ensure_clean_softap_dhcp()` **không phá hủy SoftAP đang chạy**: chỉ khởi tạo lại nếu `(WiFi.getMode() & WIFI_MODE_AP) == 0` hoặc `softAPIP() == 0.0.0.0`.
  - `handle_captive_portal_redirect()` kiểm tra `has_verified_home_wifi()`: đã có Wi-Fi nhà → chuyển thẳng `/` (điều khiển & cảm biến); chưa có → mở `/wifi`.
- **Tuyệt đối không làm (lỗi đặc thù `arduino-esp32 v2.0.17`):**
  - KHÔNG chuyển `WIFI_AP_STA -> WIFI_AP` lúc đang chạy (giết chết beacon SoftAP từ 86% xuống 0%).
  - KHÔNG gọi `WiFi.softAPdisconnect()`, `esp_wifi_set_channel()`, hoặc `esp_wifi_set_bandwidth()` khi AP đang mở.

### Khối 4 — Màn Hình Mã QR Phổ Quát & Giữ Bền Vững (`BUG-03`)
- **Files:** [src/ui/oled_dashboard.h](src/ui/oled_dashboard.h#L306-L367), [src/lighting_manager.h](src/lighting_manager.h#L173-L193), [src/main.cpp](src/main.cpp#L299-L333)
- **Logic chuẩn:**
  - OLED luôn hiển thị mã QR Wi-Fi phổ quát `WIFI_QR_BITMAP` (`WIFI:S:SmartLamp-AI;T:WPA;P:12345678;;`) kèm trạng thái `WIFI OK + IP LAN` (nếu đã nối Wi-Fi nhà) hoặc `SETUP QR`. Không dùng QR `http://smartlamp.local` vì điện thoại dễ lỗi mDNS/HTTPS.
  - Màn hình QR mở bằng **Double-Click**, **giữ nguyên vô thời hạn** (không tự đóng sau 60s, không tự đóng khi nối Wi-Fi xong, bỏ qua Long-Press khi đang mở QR) cho tới khi người dùng bấm **Single-Click** một lần để thoát.

### Khối 5 — Khiên Thanh Ghi OLED, Chuyển Màn Không Cuộn, Thông Báo Lưu & Tự Hồi Sinh Charge-Pump (`BUG-04`)
- **Files:** [src/ui/oled_dashboard.h](src/ui/oled_dashboard.h#L33-L218), [src/ui/oled_dashboard.h](src/ui/oled_dashboard.h#L365-L390), [src/lighting_manager.h](src/lighting_manager.h#L462-L485)
- **Logic chuẩn:**
  - Luôn vẽ qua `atomic_display_flush(OledScreenMode)` (Page Addressing Mode `0x20 0x02`, neo từng hàng 8px + nửa hàng 64px, tuyệt đối không gọi `display.display()`).
  - Bộ đệm so sánh trang `s_oled_shadow[1024]` chỉ đẩy I2C những hàng thay đổi (`~15–35 ms` khi chỉnh thông số trong cùng màn hình).
  - Theo dõi tường minh `enum OledScreenMode` (`MAIN`, `MENU`, `SAVED`, `QR`, `BOOT`): **chỉ gửi `0xAE → ghi GDDRAM → 0xAF`** khi `screen_mode != s_last_oled_screen` (đổi màn thật sự) → **hết hoàn toàn hiệu ứng cuộn màn từ trên xuống mà tuyệt đối không chớp đen 1 Hz trên màn chính** *(tuyệt đối không dùng `changed_count >= 4` để gửi `0xAE`)*.
  - Màn xác nhận lưu cài đặt `draw_saved_notice_screen()` hiện gọn nền đen `"DA LUU CAI DAT"` trong `1.2s` khi nhấn giữ thoát Menu; góc dưới phải thanh tiến trình Page 7 hiển thị nhãn cố định `" 45'"` tại `(100, 56)`.
  - Tiếng bíp nhấn giữ vào/thoát Menu giữ biên độ an toàn **`0.08f`** bảo vệ đường nguồn `3.3V`.
  - `enforce_hardware_shield()` gói trọn trong **1 giao dịch I2C duy nhất** toàn bộ thanh ghi hiển thị (`0xA4`, `0xA6`, `0x2E`, `0x23 0x00`, `0x20 0x02`, `0x40`, `0xA1`, `0xC8`, `0xD3 0x00`, `0xDA 0x12`, `0xA8 0x3F`, `0xD5 0x80`, `0xD9 0xF1`, `0xDB 0x40`, `0x81 0xCF`, `0xAF`); chỉ gọi `reengage_oled_charge_pump()` (`0xAE -> 0x8D 0x14 -> 0xAF`, ~`0.45 ms`) khi lỗi I2C, tương tác núm, hoặc định kỳ 15s.

### Khối 6 — Cảm Biến VL53L0X 20 Hz Non-Blocking + Cổng Trạng Thái Phần Cứng 12-Byte (`BUG-06`, `BUG-07`)
- **File:** [src/sensors_manager.h](src/sensors_manager.h#L84-L295), [recoverTofStage2()](src/sensors_manager.h#L419-L448)
- **Logic chuẩn:**
  - Khởi tạo & phục hồi (`begin()` và `recoverTofStage2()`): dùng `m_tof.setTimeout(500)` trong lúc chạy `m_tof.init()` (150 ms bị timeout hiệu chuẩn SPAD/VHV ở ~160 ms trên I2C 100kHz làm kẹt vĩnh viễn ở `60.0 cm`), cấu hình **`setSignalRateLimit(0.25f)`** + **`setMeasurementTimingBudget(50000)`** (50 ms Standard VCSEL) + **`startContinuous(0)`** (Back-to-Back ~20 Hz).
  - Đọc **Non-Blocking** mỗi `30 ms`: chỉ kiểm tra `m_tof.readReg(0x13) & 0x07` (~`0.2 ms`, không bao giờ treo vòng `while`). Khi có dữ liệu mới, đọc trọn 12 byte `m_tof.readMulti(0x14, raw_buf, 12)` và xóa ngắt `0x0B`.
  - **Cổng phần cứng (`DeviceRangeStatus = (raw_buf[0] & 0x78) >> 3`):**
    - Chỉ nhận đo hợp lệ khi **`range_status == 11`** (loại bỏ 100% khung lỗi pha/nhiễu `0, 1, 2, 3, 4, 6, 9` vốn hay trả số ma `14..86 cm`).
    - Chạm sát (`range_status == 11 && dist < 35` hoặc `range_status == 8/10 && dist < 50`): khử nhiễu 2 khung (`~100 ms`) → khóa `1.0 cm`.
    - Thoát trạng thái trống bàn (`m_consecutive_8190 >= 8`): yêu cầu **2 khung `status == 11` liên tiếp (`~100 ms`)** mới nhảy xuống giá trị mới → chặn tuyệt đối gai 1 khung hình nhưng đưa tay vào phản hồi gần như tức thì.
    - Đang bám mục tiêu: lọc trung vị 3 điểm + hệ số `75/25` (`50–100 ms`).
    - Rớt tia/rời bàn: giữ 7 khung (`~0.35s`), từ khung thứ 8 (`~0.40s`) tăng nhanh về `120.0 cm`.
    - Nếu bus treo: Stage 1 (0.44s) → Stage 2 (0.88s, timeout 500 ms) → backoff 5s để bảo vệ OLED.

### Khối 7 — Bảo Vệ Đồng Hồ Học Kết Hợp PIR + ToF (`BUG-08`)
- **File:** [src/sensors_manager.h](src/sensors_manager.h#L298-L343)
- **Logic chuẩn:**
  - Bắt đầu phiên học (`!m_presence`): cần `PIR == true` VÀ `ToF <= 80 cm`.
  - Đang học (`m_presence == true`) mà `ToF > 85 cm`:
    - Nếu **`pir_quiet`** (`!m_motion_detected` và im lặng `>= 5s`) → xác nhận rời bàn nhanh sau **`5s`** (`5000UL`).
    - Nếu **PIR vẫn đang bắt chuyển động tại bàn** → giữ phiên học tối đa **`25s`** (`25000UL`), không bao giờ tự reset về `San sang (cho)` chỉ vì ToF hụt tia vài giây.

### Khối 8 — Phản Xạ Tự Bật Đèn Trong Phòng Tối Yêu Cầu Vắng Mặt `>= 60s` (`BUG-05`)
- **File:** [src/core/offline_reflex.h](src/core/offline_reflex.h#L86-L109)
- **Logic chuẩn:**
  - Theo dõi `m_absent_since_ms`. Chỉ cho phép Reflex #3 (`Dark Arrival < 50 Lux`) tự bật đèn về 80% khi người dùng đã thực sự vắng mặt liên tục **`>= 60000 ms` (60 giây)** — loại bỏ hoàn toàn lỗi vừa tắt đèn xong thì đèn tự bật lại.

### Khối 9 — Giao Diện Web Điều Khiển Sạch Thương Mại (`BUG-09`)
- **Files:** [src/embedded_web_server.h](src/embedded_web_server.h), [src/network/captive_portal.h](src/network/captive_portal.h)
- **Logic chuẩn:** Toàn bộ giao diện `/` và `/wifi` **không chứa bất kỳ emoji/icon Unicode nào** và **không chứa chữ `"AI"`** mang tính demo (chỉ giữ tên SSID mạng nội bộ `SmartLamp-AI` nếu cần nhắc tên Wi-Fi).

---

## 3. Bảng Tra Cứu Nhanh: Triệu Chứng → So Sánh Với Mốc Chuẩn

| Triệu chứng gặp lại sau này | Mã lỗi cũ | Khối code cần kiểm tra / diff đầu tiên | Test case tự động tương ứng |
| :--- | :--- | :--- | :--- |
| Mạch tự đứng vài giây rồi reset như mới bật nguồn, OLED giật 1 cái | `BUG-01` | `vTaskDelay(2)` cuối `loop()`, `WiFi.persistent(false)`, bỏ `softAPgetStationNum()` trong `loop()` | `TestBug01_Core1WatchdogAndCpuYield` |
| Quét QR không thấy `SmartLamp-AI` hoặc báo *"không phân bổ được IP"* | `BUG-02` | Thứ tự Loa trước Wi-Fi trong `setup()`, `ensure_clean_softap_dhcp()` không đổi mode `WIFI_AP` | `TestBug02_SoftApBeaconAndDhcpIntegrity` |
| Quét QR mở `.local` lỗi hoặc màn QR tự đóng trước khi bấm nút | `BUG-03` | `draw_wifi_qr_screen()` (`WIFI_QR_BITMAP`), `handle_captive_portal_redirect()`, `lighting_manager.h` | `TestBug03_UniversalQrAndPersistentScreen` |
| Màn hình OLED tự tối đen trong khi đèn/serial vẫn chạy bình thường | `BUG-04` | `enforce_hardware_shield()` (đủ `0x23/0xD5/0xD9/0xDB/0x81`, không có `0x8D`), `reengage_oled_charge_pump()` | `TestBug04_OledBlackoutSelfHealAndWelcomeBoot` |
| Vừa tắt đèn xong, đứng/ngả người một chút thì đèn tự bật sáng lại | `BUG-05` | `m_absent_since_ms >= 60000` trong `src/core/offline_reflex.h` | `TestBug05_FalseAutoOnDarkArrivalReflex` |
| Cảm biến khoảng cách đứng chết ở `60.0 cm` dù đưa tay sát vẫn không đổi | `BUG-06` | `m_tof.setTimeout(500)` trong `recoverTofStage2()` + `5s` backoff | `TestBug06_Vl53l0xStuckAt60cmRecovery` |
| Khoảng cách nhảy loạn `14..86..120 cm` hoặc phản hồi chậm >1s | `BUG-07` | `0x14..0x1F` 12-byte burst, `range_status == 11`, `0.25 MCPS`, `50 ms`, `m_consecutive_valid >= 2` | `TestBug07_Vl53l0xFastNonBlockingHardwareStatusGate` |
| Thanh thời gian học đang đếm tự nhảy về `San sang (cho)` rồi đếm lại `00:00` | `BUG-08` | `pir_quiet` (`5000UL` vs `25000UL`) trong `src/sensors_manager.h` | `TestBug08_StudyTimerFalseResetToSanSang` |
| Xuất hiện lại icon emoji hoặc chữ `AI` trên trang web sau khi quét QR | `BUG-09` | `INDEX_HTML` (`embedded_web_server.h`) & `CAPTIVE_PORTAL_HTML` (`captive_portal.h`) | `TestBug09_CleanCommercialWebUiNoEmojisOrAiMarks` |
| Màn OLED chớp đen liên tục mỗi giây hoặc cuộn từ trên xuống khi đổi Menu | `BUG-04` | `OledScreenMode`, `screen_switched`, `s_oled_shadow` trong `oled_dashboard.h` (cấm `changed_count >= 4`) | `test_zero_wipe_instant_screen_cut_saved_notice_and_45min_label` |

---

## 4. Dấu Vân Tay SHA-256 Toàn Bộ 13 File Mã Nguồn ESP32 Tiêu Chuẩn (`src/`)

| File mã nguồn ESP32 (`src/`) | Kích thước | SHA-256 (16 ký tự đầu) |
| :--- | ---: | :--- |
| `src/audio/audio_subsystem.h` | `16,429 B` | `8130f423d311b6cf` |
| `src/boot_voice_data.h` | `273,065 B` | `f075aa94511755e9` |
| `src/config/hardware_pins.h` | `2,230 B` | `aac2aa6e92973643` |
| `src/core/offline_reflex.h` | `6,020 B` | `76d28ba686569d25` |
| `src/embedded_web_server.h` | `61,329 B` | `76014b920afac523` |
| `src/lighting_manager.h` | `22,634 B` | `4eaa9fed336fa68e` |
| `src/main.cpp` | `21,787 B` | `b9f645245f2f51e2` |
| `src/network/captive_portal.h` | `29,565 B` | `10e14f37ab9c5f1a` |
| `src/network/lan_discovery.h` | `2,370 B` | `2a941567d54e63a6` |
| `src/power_manager.h` | `23,996 B` | `abef9ba9696585f4` |
| `src/sensors_manager.h` | `24,955 B` | `f40206aa187fb83b` |
| `src/ui/oled_dashboard.h` | `29,187 B` | `9347f7a949214873` |
| `src/ui/wifi_qr_bitmap.h` | `2,978 B` | `c6d60980e70dcee9` |

