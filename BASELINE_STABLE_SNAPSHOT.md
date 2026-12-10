# SMART DESK LAMP — GOLDEN STABLE BASELINE SNAPSHOT (`2026-12-11`)

> **Mốc Git Local Chuẩn Mới Nhất (Golden Tag):** `baseline-esp-stable-2026-12-11` *(mốc trước đó: `baseline-esp-stable-2026-12-10` — chỉ lưu cục bộ, KHÔNG tự ý `git push`)*  
> Tài liệu chuẩn (Golden Reference) ghi lại toàn bộ mã nguồn ESP32-S3, Local PC Voice Hub và các khối logic đã được kiểm chứng chạy **ổn định thực tế** trên phần cứng **ESP32-S3 SuperMini (`COM3`)** để so sánh tức thì nếu sau này có bất kỳ lỗi nào tái xuất hiện.  
> Mọi bất biến (invariants) trong tài liệu này đều đã được tự động khóa bằng **14/14 bộ kiểm thử tự động** (`146/146 PASS` trên `python tests/run_all_tests.py`, gồm Suite 13 [test_bug_regression_guards.py](tests/test_bug_regression_guards.py) và Suite 14 [test_alexa_single_mic_voice.py](tests/test_alexa_single_mic_voice.py)).

### Lệnh so sánh nhanh với mã ESP32 tiêu chuẩn này
```powershell
# Xem toàn bộ thay đổi trong code ESP32 so với bản tiêu chuẩn mới nhất:
git diff baseline-esp-stable-2026-12-11 -- src/

# So sánh riêng từng subsystem (loa/mic, cảm biến, OLED, web, PC server):
git diff baseline-esp-stable-2026-12-11 -- src/audio/audio_subsystem.h
git diff baseline-esp-stable-2026-12-11 -- src/sensors_manager.h
git diff baseline-esp-stable-2026-12-11 -- src/ui/oled_dashboard.h
git diff baseline-esp-stable-2026-12-11 -- server/app.py

# Xem thống kê file nào trong src/ đã bị thay đổi:
git diff --stat baseline-esp-stable-2026-12-11 -- src/
```

---

## 1. Chỉ Số Chuẩn Thực Tế Trên Phần Cứng (Live Golden Benchmark — `COM3`)

| Hạng mục kiểm tra | Giá trị chuẩn đo thực tế (`2026-12-11`) | Ngưỡng đạt |
| :--- | :--- | :--- |
| **Ổn định ESP32-S3 & Bus I2C** | `0 lỗi crash / 0 Watchdog / 0 I2C Error`, `19 gói telemetry / 4s` | `0 lỗi` |
| **VL53L0X (`0x29`, 20 Hz Non-Blocking)** | `ONLINE`, `st=11` (100% khung hợp lệ), `Dist = 5.2–6.8 cm`, `s_8190=0` | `st=11`, phản hồi `50–100 ms` |
| **BME280 (`0x76/0x77`)** | `ONLINE`, `T=33.1°C`, `H=61.7%`, `P=1010.9 hPa` | Hợp lý, không `NaN` |
| **PIR & Đồng hồ học (`GPIO 7`)** | `ONLINE`, chuyển động & hiện diện chuẩn, không false reset | Không false reset |
| **Nguồn INA219 (`0x40..0x4F`)** | `ONLINE (DIRECT_DC)`, `5.13V`, `7.7 mA` | Không sụt áp |
| **Màn hình OLED SSD1306 (`0x3C`)** | `3/3 frames sạch`, `lit: 16.8%..17.1%`, `bar=96px`, nhãn ` 45'`, không cuộn/chớp đen | `5%..45%` lit, Page 7 `bar=96px` |
| **Loa MAX98357A (`I2S_NUM_1`)** | Ổn định 100%, hết câm ngẫu nhiên, hết `tạch tạch` / bíp rè; phát được câu dài không giới hạn 1s | Không rè, không sập OLED |
| **Ngân sách bộ nhớ ESP32-S3** | **RAM `19.4%`** (Static DRAM **`35.4%`**, **`206.7 KB` Heap trống**), **Flash `53.3%`** | DRAM `< 60%`, Flash `< 85%` |
| **Bộ kiểm thử tự động (Gate 1)** | **146/146 test cases PASSED (`100.0%`)** trên **14/14 suite** | `100% PASS` |

---

## 2. 12 Khối Logic Chuẩn & Ranh Giới Tuyệt Đối Không Vi Phạm

### Khối 1 — Trình Tự Khởi Động Sạch Nguồn & Giữ Màn Hình Chào (`BUG-02`, `BUG-04`)
- **File:** [src/main.cpp](src/main.cpp#L184-L300)
- **Logic chuẩn:**
  1. `setCpuFrequencyMhz(160)` → ổn định nguồn lạnh **`750 ms`** → 9 xung clock giải cứu bus I2C → `Wire.begin(8, 9, 100000)`.
  2. Đánh thức OLED sớm (`init_oled_display()`) và hiện ngay màn hình chào (`show_boot_voice_screen()`).
  3. Khởi tạo LED (`lighting.begin()`, giữ 0% OFF) → **phát xong toàn bộ âm thanh loa khởi động (`play_startup_chime()`, `play_boot_voice()`) TRƯỚC KHI bật Wi-Fi** → chờ nguồn yên `250 ms`.
  4. Bật Wi-Fi `WIFI_AP_STA` trên đường nguồn 3.3V phẳng lặng (`WiFi.persistent(false)`, `softAPConfig` trước `softAP`, chờ `150 ms`, `WIFI_POWER_8_5dBm`, `WIFI_PS_NONE`).
  5. Khởi tạo `sensors.begin()` + `power.begin()` → **giữ màn hình chào `1800 ms`** để cảm biến hội tụ trước khi vẽ dashboard chính.
- **Tuyệt đối không làm:** Khởi tạo Wi-Fi trước khi phát lời chào loa (xung dòng 3W làm hỏng RF PHY calibration khiến `SmartLamp-AI` mất sóng `0%`).

### Khối 2 — Nhường CPU Core 1 & Chống Watchdog Reset (`BUG-01`)
- **File:** [src/main.cpp](src/main.cpp#L302-L482)
- **Logic chuẩn:**
  - Cuối `void loop()` **BẮT BUỘC** có `vTaskDelay(pdMS_TO_TICKS(2))` để tác vụ `IDLE1` reset Task Watchdog Core 1 (`TG0WDT_SYS_RST`) và nhường CPU cho `mic_stream_task` (Core 1, Priority 1, `4 ms` yield).
  - Không gọi `WiFi.softAPgetStationNum()` trong `loop()` (~1000 Hz tranh chấp mutex Wi-Fi Core 0 làm chết DHCP).
  - Luôn đặt `WiFi.persistent(false)` trước mọi thao tác `WiFi.mode()` (tránh ghi SPI Flash gây `Interrupt wdt timeout on CPU1`).

### Khối 3 — SoftAP `SmartLamp-AI` Không Phá Sóng & Captive Portal Tự Định Tuyến (`BUG-02`, `BUG-03`)
- **File:** [src/network/captive_portal.h](src/network/captive_portal.h#L314-L414)
- **Logic chuẩn:**
  - `ensure_clean_softap_dhcp()` **không phá hủy SoftAP đang chạy**: chỉ khởi tạo lại nếu `(WiFi.getMode() & WIFI_MODE_AP) == 0` hoặc `softAPIP() == 0.0.0.0`.
  - `handle_captive_portal_redirect()` kiểm tra `has_verified_home_wifi()`: đã có Wi-Fi nhà → chuyển thẳng `/` (điều khiển & cảm biến); chưa có → mở `/wifi`.
- **Tuyệt đối không làm (lỗi đặc thù `arduino-esp32 v2.0.17`):** KHÔNG chuyển `WIFI_AP_STA -> WIFI_AP` lúc đang chạy, KHÔNG gọi `WiFi.softAPdisconnect()`, `esp_wifi_set_channel()`, hoặc `esp_wifi_set_bandwidth()` khi AP đang mở.

### Khối 4 — Màn Hình Mã QR Phổ Quát & Giữ Bền Vững (`BUG-03`)
- **Files:** [src/ui/oled_dashboard.h](src/ui/oled_dashboard.h#L306-L367), [src/lighting_manager.h](src/lighting_manager.h#L173-L193), [src/main.cpp](src/main.cpp#L306-L340)
- **Logic chuẩn:**
  - OLED luôn hiển thị mã QR Wi-Fi phổ quát `WIFI_QR_BITMAP` (`WIFI:S:SmartLamp-AI;T:WPA;P:12345678;;`) kèm trạng thái `WIFI OK + IP LAN` hoặc `SETUP QR`.
  - Màn hình QR mở bằng **Double-Click**, **giữ nguyên vô thời hạn** cho tới khi bấm **Single-Click** một lần để thoát.

### Khối 5 — Khiên Thanh Ghi OLED, Chuyển Màn Không Cuộn, Thông Báo Lưu & Tự Hồi Sinh Charge-Pump (`BUG-04`)
- **Files:** [src/ui/oled_dashboard.h](src/ui/oled_dashboard.h#L33-L221), [src/lighting_manager.h](src/lighting_manager.h#L462-L485)
- **Logic chuẩn:**
  - Luôn vẽ qua `atomic_display_flush(OledScreenMode)` (Page Addressing Mode `0x20 0x02`, tuyệt đối không gọi `display.display()`).
  - Bộ đệm `s_oled_shadow[1024]` + `enum OledScreenMode`: **chỉ gửi `0xAE → ghi GDDRAM → 0xAF`** khi đổi màn thật (`screen_switched`), tuyệt đối không dùng `changed_count >= 4`.
  - Màn `"DA LUU CAI DAT"` nền đen `1.2s`; nhãn Page 7 cố định `" 45'"` tại `(100, 56)`; tiếng bíp Menu `0.08f`.
  - `enforce_hardware_shield()` khôi phục toàn bộ thanh ghi hiển thị trong 1 giao dịch I2C; `reengage_oled_charge_pump()` tự đánh thức sau lỗi I2C / thao tác núm / 15s.

### Khối 6 — Cảm Biến VL53L0X 20 Hz Non-Blocking + Cổng Trạng Thái Phần Cứng 12-Byte (`BUG-06`, `BUG-07`)
- **File:** [src/sensors_manager.h](src/sensors_manager.h#L84-L295), [recoverTofStage2()](src/sensors_manager.h#L419-L448)
- **Logic chuẩn:**
  - `m_tof.setTimeout(500)` trong lúc `init()`, cấu hình `setSignalRateLimit(0.25f)`, `setMeasurementTimingBudget(50000)`, `startContinuous(0)` (~20 Hz).
  - Đọc Non-Blocking mỗi `30 ms` (`readReg(0x13) & 0x07` → 12 byte `0x14..0x1F`), chỉ nhận `range_status == 11`, chống gai 2 khung (`100 ms`), trung vị 3 điểm + EMA `75/25`.

### Khối 7 — Bảo Vệ Đồng Hồ Học Kết Hợp PIR + ToF (`BUG-08`)
- **File:** [src/sensors_manager.h](src/sensors_manager.h#L298-L343)
- **Logic chuẩn:** `pir_quiet` rời bàn sau `5000UL` (`5s`); khi PIR vẫn có chuyển động giữ phiên học tối đa `25000UL` (`25s`).

### Khối 8 — Phản Xạ Tự Bật Đèn Trong Phòng Tối Yêu Cầu Vắng Mặt `>= 60s` (`BUG-05`)
- **File:** [src/core/offline_reflex.h](src/core/offline_reflex.h#L103-L126)
- **Logic chuẩn:** Chỉ cho phép Reflex #3 (`Dark Arrival < 50 Lux`) tự bật đèn khi vắng mặt liên tục `>= 60000 ms`.

### Khối 9 — Giao Diện Web Điều Khiển Sạch Thương Mại + Khung Phản Hồi Từ Trợ Lý (`BUG-09`)
- **Files:** [src/embedded_web_server.h](src/embedded_web_server.h), [src/network/captive_portal.h](src/network/captive_portal.h)
- **Logic chuẩn:**
  - **Không emoji**, **không nhãn `"AI"`** (trừ SSID `SmartLamp-AI`).
  - **Không dùng micro điện thoại / laptop** (đã xóa bỏ hoàn toàn `getUserMedia` và `SpeechRecognition`). Nút `MIC` bật/tắt phần cứng INMP441 trên đèn (`/api/mic?mute=0|1`).
  - Có khung **`Phản Hồi Từ Trợ Lý`** đồng bộ từ PC Server qua `/api/voice_event` → `/api/data`.
  - Biểu đồ Oscilloscope & Spectrogram **phẳng tuyệt đối (`-60 dB` tối)** khi Mic INMP441 yên tĩnh.

### Khối 10 — Vòng Đời Loa MAX98357A Chống Treo GDMA, Chống Pop & Stream Không Giới Hạn Thời Lượng (`BUG-10`)
- **File:** [src/audio/audio_subsystem.h](src/audio/audio_subsystem.h)
- **Logic chuẩn:**
  - **Cấm dùng `i2s_stop(I2S_NUM_1)` / `i2s_start(I2S_NUM_1)`** trên ESP32-S3 IDF 4.4 (gây lỗi treo câm GDMA TX ngẫu nhiên). Thay bằng cặp `speaker_acquire()` / `speaker_release()` cài sạch `i2s_driver_install(I2S_NUM_1)` và tháo sạch `i2s_driver_uninstall(I2S_NUM_1)` + kéo `BCLK/LRC/DIN` xuống `LOW` khi nghỉ (0 rè, 0 rít 16 kHz).
  - Khai báo tường minh `.mck_io_num = I2S_PIN_NO_CHANGE` trên cả `I2S_NUM_1` (Loa) và `I2S_NUM_0` (Mic) để không đụng `GPIO 0`.
  - Thứ tự chống pop `tạch`: `i2s_zero_dma_buffer(I2S_NUM_1)` **TRƯỚC** `i2s_set_pin()`, giữ `GPIO_DRIVE_CAP_3`, ấm clock `48 ms` silence (`speaker_write_silence_ms(48)`).
  - Vòng DMA loa `6×256 = 96 ms`, xả đuôi luôn `>= 128 ms` (`max(128, tail_silence_ms)`) để nốt bíp ngắn `50 ms` phát tròn trịa 100%, không bị cắt rè. Các cảnh báo nhiều nốt (`play_startup_chime`, `triggerHunchAlert`, `triggerOverdueAlert`, `play_wifi_error_voice`) chạy liền mạch trong **1 phiên `speaker_acquire()` duy nhất**.
  - `play_boot_voice()` dùng gain an toàn `* 3` kẹp `±18,000` (tránh sụt áp MAX98357A lúc vừa cắm nguồn) + gọi `enforce_hardware_shield()`.
  - `stream_audio_from_udp()` và `stream_audio_from_serial()` stream trực tiếp từng chunk vào I2S DMA (pre-buffer `4 KB`, `VOICE_RAM_BUFFER_MAX = 8 KB` — tiết kiệm `24 KB` DRAM, **không còn giới hạn 1 giây**).
  - Tự tắt gửi gói mic INMP441 trong lúc loa đang phát + `450 ms` đuôi (`g_speaker_playing`, `g_mic_mute_until_ms`) để triệt tiêu tự vọng.

### Khối 11 — Cảnh Báo Mất Wi-Fi Bằng Giọng Nói Kiểu Alexa (`"Lỗi kết nối Wi-Fi"` x2)
- **Files:** [src/wifi_error_voice_data.h](src/wifi_error_voice_data.h), [src/core/offline_reflex.h](src/core/offline_reflex.h#L152-L184)
- **Logic chuẩn:**
  - Âm thanh `"Lỗi kết nối Wi-Fi"` lưu 100% trong **Flash `PROGMEM`** (`26,353` mẫu, `~51.5 KB` Flash, `0 byte` RAM).
  - Rớt Wi-Fi sau khi đã nối: chờ chống báo giả `5s` (`5000UL`) → phát 2 lần (1 đợt duy nhất, không spam).
  - Khởi động khi không có Wi-Fi: chờ `10s` (`10000UL`) → phát 2 lần (1 đợt duy nhất).
  - Tạm hoãn khi đang mở màn QR hoặc đổi Wi-Fi trên `/wifi`; tự reset cờ & phát bíp nhẹ khi Wi-Fi có lại.

### Khối 12 — Local PC Voice Hub Một Luồng Mic INMP441 Duy Nhất
- **File:** [server/app.py](server/app.py)
- **Logic chuẩn:**
  - Thu âm **duy nhất từ Micro INMP441 trên đèn qua `UDP 12345`** (không dùng mic laptop/điện thoại).
  - Tự bắt tay `[SHINE_DISCOVER]` (`UDP 12346`), đọc cả schema JSON lồng nhau (`SENSOR_TELEMETRY`, `POWER_TELEMETRY`), xử lý Wake Word (`"Hey Shine"`, `"Đèn ơi"`, `"Shine ơi"`) → Google STT (`vi-VN`) → thực thi lệnh đèn & trả lời cảm biến → đồng bộ chữ lên `/api/voice_event` của ESP32 → phát giọng TTS (`edge_tts` fallback Google TTS) stream từng chunk `512 B` về loa đèn (`UDP 12347`).

---

## 3. Bảng Tra Cứu Nhanh: Triệu Chứng → So Sánh Với Mốc Chuẩn

| Triệu chứng gặp lại sau này | Mã lỗi cũ | Khối code cần kiểm tra / diff đầu tiên | Test case tự động tương ứng |
| :--- | :--- | :--- | :--- |
| Mạch tự đứng vài giây rồi reset như mới bật nguồn, OLED giật 1 cái | `BUG-01` | `vTaskDelay(2)` cuối `loop()`, `WiFi.persistent(false)`, bỏ `softAPgetStationNum()` trong `loop()` | `TestBug01_Core1WatchdogAndCpuYield` |
| Quét QR không thấy `SmartLamp-AI` hoặc báo *"không phân bổ được IP"* | `BUG-02` | Thứ tự Loa trước Wi-Fi trong `setup()`, `ensure_clean_softap_dhcp()` không đổi mode `WIFI_AP` | `TestBug02_SoftApBeaconAndDhcpIntegrity` |
| Quét QR mở `.local` lỗi hoặc màn QR tự đóng trước khi bấm nút | `BUG-03` | `draw_wifi_qr_screen()` (`WIFI_QR_BITMAP`), `handle_captive_portal_redirect()`, `lighting_manager.h` | `TestBug03_UniversalQrAndPersistentScreen` |
| Màn hình OLED tự tối đen hoặc chớp đen 1 Hz / cuộn màn | `BUG-04` | `enforce_hardware_shield()`, `reengage_oled_charge_pump()`, `OledScreenMode` (`screen_switched`) | `TestBug04_OledBlackoutSelfHealAndWelcomeBoot` |
| Vừa tắt đèn xong, đứng/ngả người một chút thì đèn tự bật sáng lại | `BUG-05` | `m_absent_since_ms >= 60000` trong `src/core/offline_reflex.h` | `TestBug05_FalseAutoOnDarkArrivalReflex` |
| Cảm biến khoảng cách đứng chết ở `60.0 cm` dù đưa tay sát vẫn không đổi | `BUG-06` | `m_tof.setTimeout(500)` trong `recoverTofStage2()` + `5s` backoff | `TestBug06_Vl53l0xStuckAt60cmRecovery` |
| Khoảng cách nhảy loạn `14..86..120 cm` hoặc phản hồi chậm >1s | `BUG-07` | `0x14..0x1F` 12-byte burst, `range_status == 11`, `0.25 MCPS`, `50 ms`, `m_consecutive_valid >= 2` | `TestBug07_Vl53l0xFastNonBlockingHardwareStatusGate` |
| Thanh thời gian học đang đếm tự nhảy về `San sang (cho)` rồi đếm lại `00:00` | `BUG-08` | `pir_quiet` (`5000UL` vs `25000UL`) trong `src/sensors_manager.h` | `TestBug08_StudyTimerFalseResetToSanSang` |
| Xuất hiện lại icon emoji hoặc chữ `AI` trên trang web sau khi quét QR | `BUG-09` | `INDEX_HTML` (`embedded_web_server.h`) & `CAPTIVE_PORTAL_HTML` (`captive_portal.h`) | `TestBug09_CleanCommercialWebUiNoEmojisOrAiMarks` |
| Loa cắm nguồn chỉ rẹc 1 cái rồi câm, hoặc kêu `tạch tạch` + bíp bị rè cụt | `BUG-10` | `speaker_acquire()`/`speaker_release()` (cấm `i2s_stop`), `i2s_zero_dma_buffer` trước `i2s_set_pin`, `.mck_io_num`, xả đuôi `>= 128 ms`, gain `* 3` | `TestEsp32ChunkedAudioAndEchoMute` (Suite 14) |

---

## 4. Dấu Vân Tay SHA-256 Toàn Bộ 14 File Mã Nguồn ESP32 (`src/`) & PC Server (`server/app.py`)

| File mã nguồn tiêu chuẩn | Kích thước | SHA-256 (16 ký tự đầu) |
| :--- | ---: | :--- |
| `src/audio/audio_subsystem.h` | `26,531 B` | `5ff2559eadb6cc5e` |
| `src/boot_voice_data.h` | `273,065 B` | `f075aa94511755e9` |
| `src/config/hardware_pins.h` | `2,230 B` | `aac2aa6e92973643` |
| `src/core/offline_reflex.h` | `8,469 B` | `a4cd9204cfc73b8e` |
| `src/embedded_web_server.h` | `68,848 B` | `2dfb7cb8ab199448` |
| `src/lighting_manager.h` | `22,634 B` | `4eaa9fed336fa68e` |
| `src/main.cpp` | `22,226 B` | `f5b0387e5d741484` |
| `src/network/captive_portal.h` | `29,565 B` | `10e14f37ab9c5f1a` |
| `src/network/lan_discovery.h` | `2,370 B` | `2a941567d54e63a6` |
| `src/power_manager.h` | `23,996 B` | `abef9ba9696585f4` |
| `src/sensors_manager.h` | `24,955 B` | `f40206aa187fb83b` |
| `src/ui/oled_dashboard.h` | `29,187 B` | `9347f7a949214873` |
| `src/ui/wifi_qr_bitmap.h` | `2,978 B` | `c6d60980e70dcee9` |
| `src/wifi_error_voice_data.h` | `159,641 B` | `8dbf657d3741ffd4` |
| `server/app.py` | `63,844 B` | `e910d208faf922d5` |
