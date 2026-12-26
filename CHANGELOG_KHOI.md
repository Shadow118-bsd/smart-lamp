# Nhật Ký Thay Đổi — Nhánh `Khôi`

Tài liệu này tổng hợp toàn bộ các bản sửa lỗi, tối ưu phần cứng/firmware và nâng cấp trợ lý giọng nói đã kiểm thử (`153/153` test cases PASS) trên nhánh `Khôi`.

---

## 1. Giao diện Mobile Web UI & Chẩn đoán Micro INMP441 (Commit `5d4319a`)
* **Sửa lỗi đứng cuộn dọc trên Mobile Captive Portal (`src/embedded_web_server.h`, `src/network/captive_portal.h`):**
  * Tạm dừng `requestAnimationFrame` khi mic yên tĩnh hoặc phần tử ra khỏi màn hình (`content-visibility: auto` + `IntersectionObserver`).
  * Giảm cập nhật DOM dư thừa, bỏ `backdrop-filter: blur` nặng trên GPU mobile, chuyển bố cục `body` sang cuộn dọc chuẩn (`touch-action: pan-y`).
* **Nâng cấp thu âm Stereo Auto-L/R & Công cụ chẩn đoán silicon (`src/audio/audio_subsystem.h`, `src/main.cpp`):**
  * Dùng `I2S_CHANNEL_FMT_RIGHT_LEFT` tự động chọn kênh trái/phải thực tế của INMP441.
  * Thêm lệnh Serial `DIAG_MIC` kiểm tra 6 chế độ bus I2S (`16kHz`, `240MHz`, `48kHz`, `ONLY_RIGHT`, `STAND_MSB`, pull-up/down) để xác định chính xác lỗi phần cứng và đường dây.

---

## 2. Bảo vệ phần cứng INMP441, Loa TCP không mất gói & VAD thích nghi (Commit `b958bd6`)
* **Quy tắc & code bảo vệ micro INMP441 (`src/audio/audio_subsystem.h`, `AGENTS.md`):**
  * Khóa cứng chân `SD (GPIO 6)` ở chế độ `GPIO_MODE_INPUT` + `GPIO_PULLDOWN_ONLY` trước khi gọi `i2s_set_pin()`.
  * Hạ dòng lái xung nhịp `SCK (GPIO 5)` và `WS (GPIO 4)` xuống `GPIO_DRIVE_CAP_0` (~5 mA) để giảm vọt áp/nhiễu dội trên dây breadboard.
  * Ghi cố định các nguyên tắc phần cứng (nguồn `3.3V`, cấm hot-plug, tụ lọc `100nF`, bảo vệ cổng MEMS) vào `AGENTS.md`.
* **Chuyển luồng phát loa từ UDP sang TCP không mất gói (`src/audio/audio_subsystem.h`, `src/main.cpp`, `server/app.py`):**
  * Khắc phục triệt để lỗi rớt 1–2 âm đầu/giữa câu (*"đ...ã ắt đèn bàn"*) do tràn hàng đợi 6 gói UDP mặc định của LwIP trên ESP32.
  * PC Server phát tín hiệu `[VOICE_PULL:16000:<bytes>]` qua UDP `12347`; ESP32 tự mở kết nối TCP tới `/api/tts_pcm`, pre-buffer `4096 byte` trước khi bật loa và kéo trọn vẹn dữ liệu theo cơ chế điều khiển luồng TCP.
* **Cải thiện độ nhạy nhận giọng nói (`server/app.py`):**
  * Thêm bộ lọc thông cao `110 Hz` (`highpass_filter_pcm`) + nhấn phụ âm (`pre-emphasis` 2–4 kHz) + chuẩn hóa phân vị `99.5%`.
  * Dùng ngưỡng tách giọng thích nghi (`noise_floor_rms`) thay ngưỡng cứng cũ để không bị cắt câu `6.5s` mù quáng.
  * Thêm nút **Bấm Để Nói (Mic Đèn)** (`POST /api/ptt_listen`) trên Dashboard `http://localhost:8080` để thu 4.5s trực tiếp từ mic INMP441 không cần từ khóa đánh thức.
* **Script khởi chạy nhanh (`start_voice_server.bat`):**
  * Tự giải phóng port `8080`, mở trình duyệt Dashboard và chạy `python -u server\app.py`.

---

## 3. Phân tích Ngữ cảnh AI, Server Đa luồng & Hiệu chuẩn Sạc Pin (Commit mới nhất)
* **Phân tích ngữ cảnh, sửa lỗi STT theo trạng thái & lọc câu vô nghĩa (`server/app.py`):**
  * Nâng cấp tầng AI LLM (`call_ai_llm_with_context`, `_parse_ai_context_response`) phân loại `intent`: `"command"` / `"reply"` / `"ignore"`.
  * Thêm `is_meaningless_transcript()` tự động bỏ qua im lặng (`ignore=True`, không phát loa) đối với các câu nhiễu ngắn vô nghĩa.
  * Bổ sung sửa lỗi STT dựa trên trạng thái đèn đang bật/tắt (*"cắt đèn"* khi đang bật → tắt đèn; *"bắt đèn"* khi đang tắt → bật đèn) và ngữ cảnh sinh hoạt (*"chuẩn bị đi ngủ"*, *"tắt đèn đi ngủ"*, *"không thấy chữ"*, *"mỏi lưng quá"*).
  * Bổ sung truy vấn BH1750 cho *"ánh sáng hiện tại"* / *"cường độ ánh sáng"* và biến âm wake-word *"đầy hơi"* → *"đèn ơi"*.
* **Chuyển HTTP Server sang đa luồng (`ThreadingHTTPServer` trong `server/app.py`):**
  * Khắc phục nghẽn kết nối khi Dashboard polling `/api/status` mỗi `250ms` trùng lúc ESP32 kéo âm thanh `/api/tts_pcm` cho các câu trả lời dài.
* **Hiệu chuẩn nhận diện sạc pin qua mạch sạc (`src/power_manager.h`):**
  * Đo thực nghiệm trên tải nền thật của toàn mạch (`~155mA` khi tắt LED): nâng ngưỡng dòng nền từ `30mA` lên `260mA`, đặt ngưỡng áp sạc mạch nhỏ `V_THRESH_MODULE_CHARGE = 4.48V` (nằm giữa dải sạc `4.35–4.39V` và dải chạy pin `4.56–4.61V`), và hạ ngưỡng neo pin yếu xuống `4.30V`.
* **Kiểm thử tự động (`tests/test_alexa_single_mic_voice.py`):**
  * Bổ sung `test_context_repair_situational_life_and_nonsense_filter` — toàn bộ `149/149` test cases đạt `100% PASS`.

---

## 4. Tối ưu độ bền Pin/Flash, Câu dài & Nhận diện Wakeword (Commit mới nhất)
* **Tối ưu bảo vệ pin & độ bền bộ nhớ Flash (`src/power_manager.h`, `src/main.cpp`):**
  * Tự đồng bộ lại `100%` và xóa báo ảo `!LOW` khi mạch sạc vừa ngắt đầy (hoặc NVS kẹt `<= 2%`) mà điện áp thực tế khỏe `>= 4.55V`.
  * Hạ ngưỡng lưu NVS khẩn cấp từ `<= 4.60V` xuống `<= 4.25V || is_critical` để tránh ghi Flash liên tục mỗi 5 giây khi chạy pin bình thường.
  * Đưa khối giới hạn sáng khi pin yếu (`capBrightness(0/20)`) xuống **sau** `offline_reflex.update()` trong `src/main.cpp` để ngăn tự bật đèn đè lên ngưỡng bảo vệ pin.
* **Khôi phục đúng độ sáng trước khi tắt (`src/lighting_manager.h`):**
  * Sửa điều kiện `m_saved_brightness > 0` (thay vì `>= 40`) để các mức sáng thấp như Ban Đêm `10%` hoặc Thư Giãn `35%` được giữ nguyên khi bật lại đèn.
* **Hỗ trợ câu dài, tự sửa ý & chuẩn hóa wakeword (`server/app.py`):**
  * Nâng trần thu âm tối đa lên `10.0s` (PTT `8.5s`), giữ tự chốt sớm sau `~0.76s` im lặng.
  * Thêm `_split_multi_clauses()` và `_needs_multi_clause_resolution()` xử lý câu nhiều vế mâu thuẫn hoặc tự sửa ý (ưu tiên ý chốt cuối cùng hoặc chuyển AI Gemini nếu có key).
  * Mở rộng chuẩn hóa wakeword đứng độc lập và theo ngữ cảnh (`nàng ơi`, `bình ơi`, `bé ơi`, `đàn ơi`...) → `đèn ơi`.
* **Kiểm thử tự động (`tests/test_alexa_single_mic_voice.py`):**
  * Bổ sung `test_long_multi_clause_and_self_correction_prefers_final_intent` — đạt **`150/150` test PASS (100%)**.

---

## 5. Quy tắc Khóa Lỗi Nhóm & Nhận diện Giọng nói TinyML Offline (Commit mới nhất)
* **Bộ quy tắc khóa lỗi tự động toàn nhóm (`AGENTS.md`, `tests/test_system_integration_guards.py`):**
  * Bổ sung mục `TEAMWIDE CRITICAL INVARIANTS & REGRESSION GUARDS` vào `AGENTS.md` khóa các lỗi thực tế đã sửa (`PWM >= 20kHz`, khôi phục độ sáng `> 0%`, thứ tự `capBrightness()` sau `offline_reflex.update()`, ngưỡng lưu Flash NVS `<= 4.25V`, ngưỡng sạc `4.48V`, `ThreadingHTTPServer`).
  * Bổ sung `test_18_teamwide_power_flash_brightness_and_server_guards` tự động kiểm tra và cảnh báo nếu có thành viên vô tình làm tái phát lỗi (`151/151` test PASS).
* **Tích hợp TinyML Offline trực tiếp trên ESP32-S3 (`lib/CallMeKohi-project-1_inferencing/`, `src/audio/tinyml_voice.h`, `src/audio/audio_subsystem.h`, `src/main.cpp`):**
  * Nhúng mô hình Edge Impulse `Quantized (int8)` (độ chính xác validation `92.5%`, `ROC AUC 0.99`) nhận diện **6 lệnh offline** (`bat_den`, `tat_den`, `hoc_bai`, `doc_sach`, `tang_sang`, `giam_sang`) và lọc `noise` / `unknown` mà không cần PC Server hay Wi-Fi.
  * Tối ưu chống sụt áp khi chạy pin & độ nhạy phản hồi: chỉ suy luận khi `g_mic_last_peak >= 750`, độ tin cậy `>= 0.78`, `cooldown 1.2s` (`400ms` nếu chưa khớp), xóa sạch `s_tinyml_ring` sau mỗi lệnh, tắt ghi toast `"Đã lưu cài đặt"` (`commitNvs = false`), tạm dừng khi mở mã QR, và chỉ chạy song song với Wi-Fi khi đang cắm nguồn USB (`power.isDirectDc()`) để tránh sụt áp trên pin.
  * Ngân sách bộ nhớ Gate 2: `Flash 57.9%`, `Static DRAM 49.4%` (còn dư `161.8 KB` Heap).

---

## 6. Ghép Chọn Lọc Phúc & Huy, Chống Sọc QR OLED, Phổ Quang Realtime & Khóa Ổn Định Mic/Wi-Fi/Loa (Commit `e6caf18`)
* **Ghép có chọn lọc các cải tiến an toàn từ nhánh `Phúc` và `Huy` (không gây xung đột phần cứng/TinyML):**
  * **Núm xoay KY-040 (`src/lighting_manager.h`, từ nhánh `Huy`):** Chuyển sang Hardware Timer 0 polling `2 kHz` (`500 µs`, đọc `GPIO_IN_REG` + `portMUX_TYPE`) giúp xoay mượt, chống nhiễu xung; đồng thời bỏ hiển thị màn thông báo `"DA LUU CAI DAT"` khi nhận lệnh giọng nói/điều khiển từ xa (`setLampState()`).
  * **Quản lý nguồn pin (`src/power_manager.h`, kết hợp `Huy` + `Phúc`):** Thêm I2C Glitch Guard (`2.50V–6.50V`), Boot/Source Transition Grace `5s`, Debounce `6–15s` cho các mốc neo điện áp đáy (chống tụt `%` ảo), giữ ngưỡng đếm xả đèn thực tế `current_mag >= 240.0f`.
  * **PC Server & Giao thức Loa/Trạng thái (`server/app.py`, `src/main.cpp`, `src/audio/audio_subsystem.h`, từ nhánh `Phúc`):** Thêm TTS RAM cache LRU40, timeout `2.5s` Edge TTS, chuẩn hóa văn bản đọc, hàng đợi loa tuần tự (`g_speaker_queue`) + ID định danh PCM (`/api/tts_pcm?id=<id>`), đồng bộ trạng thái đèn `LAMP_STATE` JSON lên dashboard, và dò LAN đa subnet (`/23`, `/22`, `smartlamp.local`).
* **Sửa triệt để lỗi sọc đen camera khi quét QR OLED (`src/ui/oled_dashboard.h`, `tests/test_bug_regression_guards.py`):**
  * Đổi thanh ghi tần số dao động nội `SSD1306_SETDISPLAYCLOCKDIV (0xD5)` từ `0x80` $\rightarrow$ **`0xF0`** (tốn `0` byte RAM/Flash) để triệt hiện tượng rolling-shutter banding trên camera điện thoại.
* **Khắc phục triệt để rớt gói Wi-Fi, `ENOMEM (12)`, nhiệt độ chip & cắt tiếng loa (`src/main.cpp`, `src/audio/audio_subsystem.h`):**
  * **Adaptive Noise-Floor VAD:** Thay ngưỡng cố định `320` bằng ngưỡng thích nghi `s_noise_peak * 1.55f` (khóa chặt `380..520`) và `s_noise_mae * 1.55f` (`52..85`), **chỉ cập nhật nền ồn khi `max_peak < 380`** — loại bỏ hoàn toàn cơn bão `60 ENOMEM/2s` khi phòng ồn buổi tối (~`330`) mà không tự khóa giọng nói.
  * **Tự phục hồi `[NET_HEAL]` & khóa QR:** Khi `s_enomem_streak >= 8`, tự xả bộ đệm `1.5s` và rebind `udp_audio` (backoff nhẹ `50ms / 250ms`); chỉ dừng gửi UDP mic khi `lighting.isQrScreenActive()` (tránh tắt mic ngầm khi điện thoại dính `SmartLamp-AI`).
  * **Ổn định RF & hạ nhiệt ESP32-S3 SuperMini:** Chạy CPU **`80 MHz`** (`setCpuFrequencyMhz(80)`, giữ nguyên APB `80 MHz`, hạ `ChipT` từ `75.3°C` xuống `~67.3°C`), khóa chuẩn **`802.11b/g`** trên `WIFI_IF_STA`, và khóa lại `WiFi.setSleep(false)` + `WIFI_PS_NONE` + `WIFI_POWER_8_5dBm` ngay trong sự kiện `ARDUINO_EVENT_WIFI_STA_GOT_IP` (đưa `ping 1024 byte` từ `50% loss / 3400ms` về `0% loss / 4–51ms`). Thêm chẩn đoán `Heap`, `MaxBlk`, `ChipT` vào `[LAMP_NET]` & `WIFI_INFO`.
  * **Loa TCP đọc trọn câu:** Đặt `g_speaker_playing = true` và `g_udp_backoff_until_ms` ngay trước `client.connect()`, tạm dừng telemetry UDP khi loa đang phát (`udp_tx_allowed`), và chờ rút sạch buffer `500ms` (`disc_ms`) sau `!client.connected()`.
* **Chống tạp âm rời rạc cho TinyML Offline (`src/audio/tinyml_voice.h`):**
  * Bổ sung đếm nhịp tiếng nói liên tục (`s_tinyml_active_hits >= 5`) và kiểm tra khoảng cách nhãn top 1 – top 2 (`best_val - second_val >= 0.40f`) để chặn tiếng bóc bịch bánh / lách tách kích nhầm lệnh.
* **Dashboard Sơ Đồ Phổ Quang Thời Gian Thực & Sửa Đồng Âm (`server/app.py`):**
  * Thêm biểu đồ **Sơ Đồ Phổ Quang (`specCanvas`, 0–8 kHz Waterfall)** ngay dưới sóng âm, rút chu kỳ cập nhật dashboard xuống `80ms` (`pollStatusLoop`), hạ ngưỡng cắt nền hiển thị `180 -> 60`, giữ `pre-emphasis 0.35`, và bổ sung sửa đồng âm từ log thật (`đèn hơi`, `đèn ngôi`, `đèn nói`, `đẹp để`, `nghỉ ngơi`, `tăng thuế`).
* **Khóa hồi quy & Kiểm thử tự động (`AGENTS.md`, `tests/test_system_integration_guards.py`):**
  * Chuẩn hóa ngưỡng `PWM_FREQ >= 20000`, thêm `test_19` (khóa chống ồn TinyML) và `test_20` (khóa Adaptive VAD `380..520` / `max_peak < 380`, `[NET_HEAL]`, `setCpuFrequencyMhz(80)`, `802.11b/g` + `GOT_IP`, `disc_ms`, `pre-emphasis 0.35`), đạt **`153/153` test cases PASS (100.0%)**, **Gate 2** (`Flash 58.3%`, `Static DRAM 49.3%`), và **Gate 3** thực tế trên mạch `COM3` PASS 100%.

---

## 7. Tăng Pre-Buffer Loa 8KB & Đồng Bộ Ngưỡng Đếm Xả Pin với Nhánh `Huy` (Commit `18b7680`)
* **Ổn định phát giọng nói TCP khi mạch nóng hoặc mạng dao động (`src/audio/audio_subsystem.h`):**
  * Tăng `VOICE_PREBUFFER_BYTES` từ `4096` lên **`8192` byte** (~`256ms` @ 16kHz 16-bit mono, tận dụng trọn vùng đệm 8KB sẵn có, tốn `0` byte RAM thêm) để hấp thụ độ trễ Wi-Fi trước khi bật I2S loa.
  * Kéo dài thời gian chờ rút trọn bộ đệm sau khi server đóng TCP (`disc_ms`: `500ms` $\rightarrow$ **`1000ms`**) và timeout không có gói (`last_rx_ms`: `3000ms` $\rightarrow$ **`5000ms`**) để tránh cắt cụt câu khi chỉ kịp phát 1–2 chữ.
  * Giảm nhẹ hệ số gain phần mềm từ `11/10` (`1.1x`) xuống **`9/10` (`0.9x`)** để giảm dòng đỉnh trên đường 5V MAX98357A và tránh méo tiếng; xóa dòng log `[TCP AUDIO RX DONE]` bị in trùng.
* **Đồng bộ hoàn toàn `src/power_manager.h` với nhánh `Huy`:**
  * Đổi lại ngưỡng đếm bộ đo thử xả pin (`m_used_mah`, `m_discharge_sec`) từ `current_mag >= 240.0f` về **`current_mag >= 20.0f`** (`git diff origin/Huy -- src/power_manager.h` = 0 dòng khác biệt, không xung đột khi merge).
* **Kiểm chứng 3 Gate:** Gate 1 **`153/153` PASS (100%)**, Gate 2 **Flash `58.3%` / Static DRAM `49.3%`**, Gate 3 phần cứng thực tế trên `COM3` **PASS 100%**.

---

## 8. Mở TinyML Khi Cắm Nguồn Mạch Sạc (Không Mở PC Server) (Commit mới nhất)
* **Mở rộng điều kiện nguồn ngoài cho TinyML Offline (`src/main.cpp`):**
  * Cập nhật `allow_tinyml` từ `power.isDirectDc()` sang **`(power.isDirectDc() || power.isCharging())`** để khi cắm nguồn vào **cổng mạch sạc** (có Wi-Fi nhưng chưa mở PC Server) vẫn nhận lệnh giọng nói TinyML, đồng thời vẫn giữ nguyên khóa chặn chạy chồng `Wi-Fi + TinyML` khi chạy **pin thuần** và tạm dừng khi bật màn hình QR (`!lighting.isQrScreenActive()`).
* **Đồng bộ quy tắc khóa & bộ kiểm thử (`AGENTS.md`, `tests/test_system_integration_guards.py`):**
  * Cập nhật Rule #7 trong `AGENTS.md` và assertion trong `test_19` để khóa chặt điều kiện `(power.isDirectDc() || power.isCharging())`.
* **Kiểm chứng 3 Gate:** Gate 1 **`153/153` PASS (100%)**, Gate 2 **Flash `58.3%` (`1,223,360` bytes) / Static DRAM `49.3%`**, Gate 3 phần cứng thực tế trên `COM3` **PASS 100%**.
