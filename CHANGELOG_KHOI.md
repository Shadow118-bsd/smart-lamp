# Nhật Ký Thay Đổi — Nhánh `Khôi`

Tài liệu này tổng hợp toàn bộ các bản sửa lỗi, tối ưu phần cứng/firmware và nâng cấp trợ lý giọng nói đã kiểm thử (`149/149` test cases PASS) trên nhánh `Khôi`.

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
