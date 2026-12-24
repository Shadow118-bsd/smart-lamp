# QUY ĐỊNH VÀ QUY ƯỚC PHÁT TRIỂN HỆ THỐNG (RULE.md)
## Dự Án: Đèn Bàn Thông Minh (Smart Desk Lamp — Hybrid Edge-First Architecture)

---

> **MỤC ĐÍCH TÀI LIỆU:**
> Tài liệu này hệ thống hóa toàn bộ các **quy định bắt buộc (Mandatory Rules)**, **quy ước lập trình quan sát được (Observed Conventions)** và các **điểm cần xác nhận (Pending Clarifications)** trong toàn bộ codebase của dự án Đèn Bàn Thông Minh.
> 
> Mọi thành viên trong nhóm và các AI Assistant khi tiếp nhận task, viết mã nguồn mới hoặc bảo trì hệ thống **BẮT BUỘC** phải tuân thủ tài liệu này để đảm bảo:
> 1. Code đồng nhất tuyệt đối về cấu trúc, vị trí file và phong cách lập trình.
> 2. Không phá vỡ (breaking changes) giao tiếp hoặc dữ liệu của module thành viên khác.
> 3. Tuyệt đối bảo vệ cấu hình phần cứng đã hiệu chuẩn và quy định an toàn Git của dự án.

---

# MỤC LỤC
1. [Nguyên Tắc Thứ Bậc Chuẩn Mực (Hierarchy of Truth)](#1-nguyên-tắc-thứ-bậc-chuẩn-mực-hierarchy-of-truth)
2. [Các Quy Định Đã Khai Báo (Declared Rules)](#2-các-quy-định-đã-khai-báo-quy-định-đã-khai-báo)
3. [Quy Ước Cấu Trúc Thư Mục & Phân Chia Trách Nhiệm](#3-quy-ước-cấu-trúc-thư-mục--phân-chia-trách-nhiệm-quy-ước-quan-sát-được)
4. [Quy Ước Đặt Tên (Naming Conventions)](#4-quy-ước-đặt-tên-naming-conventions-quy-ước-quan-sát-được)
5. [Quy Ước Giao Tiếp & Giao Thức Liên Module (Shared Contracts)](#5-quy-ước-giao-tiếp--giao-thức-liên-module-quy-ước-quan-sát-được)
6. [Quy Ước Cấu Hình, Logging & Xử Lý Lỗi](#6-quy-ước-cấu-hình-logging--xử-lý-lỗi-quy-ước-quan-sát-được)
7. [Vùng Cấm Thay Đổi Tùy Tiện (No-Touch Zones)](#7-vùng-cấm-thay-đổi-tùy-tiện-quy-định-bắt-buộc)
8. [Quy Trình Build, Test & Kiểm Tra Khi Hoàn Thành Task](#8-quy-trình-build-test--kiểm-tra-khi-hoàn-thành-task)
9. [Danh Mục Các Điểm Cần Xác Nhận (Inconsistencies & Clarifications)](#9-danh-mục-các-điểm-cần-xác-nhận-cần-xác-nhận)
10. [Hướng Dẫn Trả Lời 8 Câu Hỏi Thực Tế Khi Phát Triển Code](#10-hướng-dẫn-trả-lời-8-câu-hỏi-thực-tế-khi-phát-triển-code)

---

# 1. NGUYÊN TẮC THỨ BẬC CHUẨN MỰC (HIERARCHY OF TRUTH)

Khi phát hiện sự không đồng nhất giữa tài liệu, lời mô tả và mã nguồn thực tế, mọi quyết định kỹ thuật phải tuân thủ thứ bậc ưu tiên sau:

```
┌────────────────────────────────────────────────────────────────────────┐
│  CẤP 1: TÀI LIỆU ĐẶC TẢ KIẾN TRÚC & NGHIỆP VỤ CHUẨN                    │
│  - BaoCaoTongThe.md, PhanTIchNghiepVu.md, RULE.md                      │
├────────────────────────────────────────────────────────────────────────┤
│  CẤP 2: QUY ĐỊNH BẢO VỆ PHẦN CỨNG & AN TOÀN GIT (IMMUTABLE LOCKS)       │
│  - AGENTS.md, GEMINI.md (Khóa chân GPIO, Strict Git Push Lock)         │
├────────────────────────────────────────────────────────────────────────┤
│  CẤP 3: SOURCE CODE ĐANG CHẠY THỰC TẾ (NGUỒN ĐỐI CHIẾU - AUDIT TARGET) │
│  - src/main.cpp, src/lighting_manager.h, src/sensors_manager.h...       │
├────────────────────────────────────────────────────────────────────────┤
│  CẤP 4: CÁC FILE CẤU HÌNH HỆ THỐNG & MANIFEST                           │
│  - platformio.ini, Dockerfile, docker-compose.yml, CMakeLists.txt      │
├────────────────────────────────────────────────────────────────────────┤
│  CẤP 5: LỜI MÔ TẢ TRUYỀN MIỆNG / GHI CHÚ RỜI RẠC                       │
└────────────────────────────────────────────────────────────────────────┘
```

> **[QUY TẮC MỚI VỀ SOURCE CODE & TÀI LIỆU - BẮT BUỘC TUÂN THỦ]:**
> 1. **Tài liệu kiến trúc và nghiệp vụ giữ vai trò chuẩn mực định hướng.** Mọi yêu cầu tính năng, thuật toán và phân rã chức năng phải bám sát theo `BaoCaoTongThe.md` và `PhanTIchNghiepVu.md`.
> 2. **Source code CHỈ LÀ NGUỒN ĐỐI CHIẾU THỰC NGHIỆM (Reference/Audit Target), KHÔNG PHẢI CHÂN LÝ TỐI CAO:**
>    - Trong thực tế kiểm tra codebase, source code có thể chứa mã demo, code chạy thử nghiệm cục bộ, hoặc các đoạn vá lỗi tạm bợ chưa được thẩm định/chuẩn hóa.
>    - Do đó, **không được mặc định coi source code luôn luôn đúng** để tự ý phủ nhận hoặc đè bẹp các đặc tả trong tài liệu kỹ thuật.
> 3. **GIAO THỨC XỬ LÝ KHI PHÁT HIỆN BẤT NHẤT (DISCREPANCY PROTOCOL):**
>    - Khi phát hiện mã nguồn thực tế đi ngược lại hoặc sai khác so với tài liệu kỹ thuật và phân tích nghiệp vụ, lập trình viên / AI Assistant **BẮT BUỘC PHẢI BÁO CÁO RÕ RÀNG VÀ MINH BẠCH CHO NGƯỜI DÙNG**:
>      - Vị trí sai khác (tên file, số dòng).
>      - Nội dung sai khác giữa code và tài liệu là gì.
>      - Phân tích nguyên nhân (do code demo, do giới hạn linh kiện phần cứng, hay do tài liệu chưa cập nhật).
>    - **TUYỆT ĐỐI KHÔNG ĐƯỢC TỰ Ý**:
>      - Không tự tiện sửa code theo tài liệu khi chưa có sự đồng ý của người dùng.
>      - Không tự tiện lấy code làm lý do để kết luận tài liệu sai hoặc tự ý xóa bỏ đặc tả nghiệp vụ.
>    - Quyết định cuối cùng (sửa code cho khớp tài liệu hay điều chỉnh tài liệu theo kết quả đo đạc phần cứng) hoàn toàn thuộc quyền phê duyệt của người dùng.

---

# 2. CÁC QUY ĐỊNH ĐÃ KHAI BÁO [QUY ĐỊNH ĐÃ KHAI BÁO]

### 2.1. Quy Định Tuyệt Đối Về Git (Strict Git Push Lock)
- **Nội dung:** Tuyệt đối **KHÔNG ĐƯỢC** chạy lệnh `git push` lên bất kỳ remote branch hay repository nào dưới mọi hình thức, trừ khi người dùng ra lệnh bằng văn bản rõ ràng và trực tiếp (ví dụ: *"push code"*, *"đẩy code lên git"*).
- **Phạm vi áp dụng:** Toàn bộ dự án, mọi lập trình viên và AI Assistant.
- **Căn cứ:** `AGENTS.md` (Mục "IMMUTABLE RULE: NO GIT PUSH"), `GEMINI.md` (Mục "STRICT GIT PUSH LOCK").
- **Hành vi cho phép:** Mọi chỉnh sửa mã nguồn, biên dịch (`build`), chạy kiểm thử (`test`) và tạo commit cục bộ (`git commit`) đều được phép thực hiện tại local.

### 2.2. Khóa Cứng Phần Cứng Subsystem Cảm Biến (Hardware Lock — Module 2)
- **Nội dung:** Toàn bộ chân kết nối, tần số xung, cấu hình khởi tạo và giải thuật chống nhiễu ToF đã được kiểm nghiệm thực tế và khóa cứng. Tuyệt đối **KHÔNG ĐƯỢC THAY ĐỔI, TÁI CẤU TRÚC HOẶC GHI ĐÈ**.
- **Phạm vi áp dụng:** `src/sensors_manager.h`, `main/smart_lamp_module2_sensors/sensors_manager.h` và các khai báo chân ngoại vi trong `src/main.cpp`.
- **Căn cứ:** `AGENTS.md` (Mục 1, 2, 3, 4, 5).
- **Chi tiết phần cứng khóa cứng:**
  - **I2C Bus:** SDA = `GPIO 8`, SCL = `GPIO 9`. Tần số chuẩn: **100kHz** (`100000`), Hardware Timeout: **100ms** (`Wire.setTimeOut(100)`). Chia sẻ chung cho: BME280 (`0x76`/`0x77`), VL53L0X (`0x29`), BH1750 (`0x23`/`0x5C`), OLED SSD1306 (`0x3C`/`0x3D`).
  - **PIR Motion Sensor:** Chân tín hiệu OUT = `GPIO 7` (Digital Input).
  - **I2S Audio Amplifier (MAX98357A):** BCLK = `GPIO 10`, LRC = `GPIO 11`, DIN = `GPIO 12`. Chân GAIN nối GND (Mức khuếch đại 12dB). Tần số lấy mẫu 16kHz 16-bit Mono.
  - **Micro I2S (INMP441):** WS = `GPIO 4`, SCK = `GPIO 5`, SD = `GPIO 6`. L/R nối GND (Left channel). Cổng I2S: `I2S_NUM_0`.
  - **Rotary Encoder (KY-040):** CLK = `GPIO 2`, DT = `GPIO 3`, SW = `GPIO 43`.
  - **Dual LED PWM Driver (MOSFET LR7843):** Warm LED = `GPIO 13` (`PWM_CH_WARM = 2`), Cool LED = `GPIO 1` (`PWM_CH_COOL = 3`).
- **Giải thuật Anti-Spiking Hysteresis của VL53L0X:**
  - Khoảng cách $<3.5\text{cm}$ hoặc $=0$: Tay che mắt cảm biến $\rightarrow$ kẹp cứng về `1.0cm` (`[CUI SAT!]`).
  - Mã lỗi $8190$ ($8191$):
    - Nếu khoảng cách trước đó $<20\text{cm}$: người dùng quá sát vùng mù $\rightarrow$ kẹp về `1.0cm`.
    - Nếu khoảng cách trước đó $<60\text{cm}$ và lỗi tồn tại $<20$ frames ($<1.2\text{s}$): **GIỮ NGUYÊN KHOẢNG CÁCH CŨ**. Tuyệt đối không nhảy vọt lên 120cm.
    - Nếu lỗi kéo dài $\ge 20$ frames ($>1.2\text{s}$): Bàn thực sự trống $\rightarrow$ trôi nhẹ về `120.0cm` (`[ROI BAN]`).
  - Dữ liệu hợp lệ ($35\text{mm} \dots 1200\text{mm}$): Bộ lọc phản hồi $g\_distance\_cm = (0.60 \times raw\_cm) + (0.40 \times g\_distance\_cm)$.

### 2.3. Cấu Hình Năng Lượng & Dynamic Frequency Scaling (DFS)
- **Nội dung:** Hệ thống chạy nguồn trực tiếp **5V USB-C**, vi điều khiển ESP32-S3 bắt buộc chạy ở tần số **160MHz** (`setCpuFrequencyMhz(160)`).
- **Căn cứ:** `src/main.cpp` (dòng 908).
- **Lý do kỹ thuật:** Giảm 40% điện năng tiêu thụ, triệt tiêu nhiệt lượng phát sinh giúp chip mát mẻ ($32^\circ\text{C}-36^\circ\text{C}$), không làm sai lệch kết quả đo của cảm biến nhiệt độ BME280 và bảo toàn độ chính xác của clock Timer LEDC / I2S DMA.

---

# 3. QUY ƯỚC CẤU TRÚC THƯ MỤC & PHÂN CHIA TRÁCH NHIỆM [QUY ƯỚC QUAN SÁT ĐƯỢC]

Codebase hiện tại được tổ chức thành 4 phân vùng chính với ranh giới trách nhiệm cực kỳ rõ ràng:

```
smart-lamp/
├── src/                                  # [FIRMWARE TÍCH HỢP CHÍNH - PLATFORMIO]
│   ├── main.cpp                          # Điều phối chính: PWM LED, Rotary FSM, OLED UI, Audio I2S, UDP
│   ├── sensors_manager.h                 # 🔒 Module Cảm Biến Khóa Cứng (BME280, ToF, PIR, BH1750)
│   └── boot_voice_data.h                 # Dữ liệu âm thanh khởi động đóng gói Flash PROGMEM
│
├── components/voice/                     # [COMPONENT VOICE THUẦN ESP-IDF - MODULE 1]
│   ├── include/                          # Header interfaces: voice.h, voice_command.h, voice_batch.h...
│   ├── src/                              # Source C: voice.c, voice_parser.c, voice_state.c, voice_udp.c...
│   └── test/test_voice.c                 # Unit test kiểm thử parser lệnh
│
├── main/                                 # [CÁC SKETCH TEST PHỤ & ENTRY POINT IDF]
│   ├── main.c                           # Entry point ESP-IDF test voice độc lập
│   └── smart_lamp_module2_sensors/       # Sketch Arduino độc lập test riêng module cảm biến 2
│
├── scratch/                              # [SERVER BACKEND PYTHON, EDGE AI & TOOLS]
│   ├── udp_receiver.py                   # Server chính: Web Dashboard 8088, NLU Fast Path + Ollama, UDP Audio
│   ├── esp32_flasher.py                  # Công cụ patch cấu hình Wi-Fi & nạp binary
│   ├── generate_boot_voice.py            # Tool sinh mảng boot_voice_data.h từ file mp3
│   ├── test_speaker.py                   # Script test sinh âm thanh Edge-TTS & Google TTS
│   └── requirements.txt                  # Thư viện Python phụ thuộc
│
├── platformio.ini                        # Cấu hình biên dịch chính cho bo mạch ESP32-S3
├── CMakeLists.txt                        # Cấu hình build hệ thống ESP-IDF
├── Dockerfile & docker-compose.yml       # Triển khai container hóa Server Python + Ollama AI
├── nap_firmware.bat                      # Script 1-click build & flash firmware bằng PlatformIO
└── run_app.bat                           # Script 1-click khởi chạy Server Python 8088
```

### 3.1. Phân Chia Logic Nghiệp Vụ Giữa Các Thành Phần

| Thành phần | Logic BẮT BUỘC đặt tại đây | Logic TUYỆT ĐỐI CẤM đặt tại đây |
| :--- | :--- | :--- |
| **`src/main.cpp`** | • Điều khiển xung PWM LED Dual CCT qua LEDC.<br>• Máy trạng thái Ben Buxton FSM cho Rotary Encoder.<br>• Menu cài đặt và render giao diện OLED SSD1306.<br>• Phân tích cú pháp chuỗi điều khiển `[SET_LAMP:...].`<br>• Quản lý lưu/đọc cấu hình Flash NVS. | • Không tự ý đọc trực tiếp thanh ghi I2C cảm biến (phải qua `sensors_manager.h`).<br>• Không nhúng giải thuật AI/NLU cồng kềnh vào vi điều khiển.<br>• Không thực hiện các vòng lặp delay chặn (`blocking delay`) trong `loop()`. |
| **`src/sensors_manager.h`** | • Khởi tạo và đọc chu kỳ Fast (60ms) / Slow (1000ms) cảm biến.<br>• Lọc nhiễu ToF Anti-Spiking Hysteresis.<br>• Hợp nhất cảm biến Sensor Fusion (PIR + ToF).<br>• Đóng gói JSON broadcast telemetry qua UDP/Serial. | • Không điều khiển đèn LED.<br>• Không ghi Flash NVS.<br>• Không gọi các hàm UI/OLED. |
| **`components/voice/`** | • Thu âm I2S DMA từ INMP441.<br>• Quản lý hàng đợi RingBuffer âm thanh FreeRTOS.<br>• Định nghĩa struct `VoiceCommand`, `VoiceCommandBatch`.<br>• Máy trạng thái Voice Session State Machine. | • Không can thiệp vào chân PWM LED.<br>• Không đọc bus I2C của màn hình hoặc cảm biến. |
| **`scratch/udp_receiver.py`** | • Thuật toán Action Verb Clause Splitter bóc tách câu.<br>• Định tuyến Hybrid NLU: Fast Path Levenshtein + Ollama SLM.<br>• Bộ lọc phủ định Negation Guard ("đừng", "không").<br>• Động cơ gom trạng thái State Coalescing & Alt-Tab Swap.<br>• Web Server Dashboard (Port 8088) qua Server-Sent Events (SSE). | • Không điều khiển trực tiếp phần cứng ngoại vi mà không thông qua chuỗi lệnh gửi xuống ESP32. |

---

# 4. QUY ƯỚC ĐẶT TÊN (NAMING CONVENTIONS) [QUY ƯỚC QUAN SÁT ĐƯỢC]

### 4.1. Quy Ước Trong Mã Nguồn C / C++ (`src/`, `components/`)

- **Tên File:** Dùng chữ thường cách nhau bằng dấu gạch dưới (`snake_case`).
  - Ví dụ: `main.cpp`, `sensors_manager.h`, `boot_voice_data.h`, `voice_command.h`, `voice_parser.c`.
- **Tên Class & Struct:** Dùng kiểu lạc đà hoa đầu từ (`PascalCase`).
  - Ví dụ: `class SensorsManager`, `struct LampPreset`, `struct VoiceCommand`, `struct VoiceCommandBatch`.
- **Tên Biến Toàn Cục (Global Variables):** **BẮT BUỘC** có tiền tố `g_` kết hợp `snake_case`.
  - Căn cứ trong `src/main.cpp`:
    - `g_oled_online`, `g_speaker_online`, `g_mic_online`, `g_mic_active_listening`, `g_mic_last_peak`
    - `g_lamp_brightness`, `g_lamp_cct`, `g_lamp_mode`
    - `g_menu_active`, `g_menu_cursor`, `g_rotary_delta`, `g_is_quick_adjust`, `g_oled_need_refresh`
- **Tên Biến Tĩnh / Nội Bộ File (Static Variables):** **BẮT BUỘC** có tiền tố `s_` kết hợp `snake_case`.
  - Căn cứ trong `src/main.cpp` & `components/voice/`:
    - `s_rotary_fsm_state`, `s_voice_ram_buffer`, `s_btn_last_raw`, `s_btn_press_start`
    - `s_audio_sock`, `s_event_sock`, `s_wifi_connected`
- **Tên Macro, Hằng Số & Enum:** Dùng toàn chữ hoa (`UPPER_CASE_SNAKE_CASE`) kèm tiền tố định danh chức năng:
  - Chân phần cứng: Tiền tố `PIN_` $\rightarrow$ `PIN_I2C_SDA`, `PIN_LED_WARM`, `PIN_ROTARY_CLK`, `PIN_I2S_BCLK`.
  - Cấu hình PWM: Tiền tố `PWM_` $\rightarrow$ `PWM_FREQ`, `PWM_RES`, `PWM_MAX_DUTY`, `PWM_CH_WARM`.
  - Mạng & Cổng: `WIFI_SSID`, `UDP_TELEMETRY_PORT`, `UDP_AUDIO_PORT`, `UDP_SPEAKER_PORT`.
  - Lệnh Voice Enum: Tiền tố `CMD_` $\rightarrow$ `CMD_POWER_ON`, `CMD_SET_BRIGHTNESS`, `CMD_SET_MODE`.
  - Chế độ Đèn Enum: Tiền tố `MODE_` $\rightarrow$ `MODE_STUDY`, `MODE_READING`, `MODE_NIGHT`.
  - FSM Núm xoay: Tiền tố `R_` / `DIR_` $\rightarrow$ `R_START`, `R_CW_FINAL`, `DIR_CW`, `DIR_CCW`.
- **Tên Hàm:**
  - Hàm toàn cục: Dùng `snake_case()`.
    - Ví dụ: `init_rotary_and_leds()`, `apply_led_pwm()`, `update_rotary_encoder()`, `process_control_command()`.
  - Phương thức công khai của Class: Dùng `camelCase()`.
    - Ví dụ trong `SensorsManager`: `getDistanceCm()`, `getTemperature()`, `isPresence()`, `broadcastTelemetry()`.

### 4.2. Quy Ước Trong Mã Nguồn Python (`scratch/`)

- **Tên File:** Dùng `snake_case.py`. (Ví dụ: `udp_receiver.py`, `esp32_flasher.py`).
- **Tên Biến Toàn Cục:** Dùng tiền tố `g_` kết hợp `snake_case`.
  - Căn cứ trong `scratch/udp_receiver.py`:
    - `g_system_state`, `g_previous_state`, `g_sensor_data`
    - `g_is_recording`, `g_status`, `g_transcripts`, `g_sse_clients`, `g_wake_window_until`
- **Tên Hằng Số Cấu Hình:** Dùng toàn chữ hoa (`UPPER_CASE_SNAKE_CASE`).
  - Ví dụ: `AUDIO_PORT = 12345`, `EVENT_PORT = 12346`, `WEB_PORT = 8088`, `RECORDINGS_DIR = 'recordings'`.
- **Tên Hàm:** Dùng `snake_case()`.
  - Ví dụ: `dispatch_hardware_control_action()`, `update_system_state()`, `parse_vietnamese_command()`.

---

# 5. QUY ƯỚC GIAO TIẾP & GIAO THỨC LIÊN MODULE [QUY ƯỚC QUAN SÁT ĐƯỢC]

Đây là các bản giao kèo (Contracts) bất biến giữa các module. Mọi thay đổi về cấu trúc hay thứ tự dữ liệu sẽ làm hỏng kết nối toàn hệ thống.

### 5.1. Khung Truyền Lệnh Xuống Phần Cứng: `[SET_LAMP:...]`
Giao tiếp giữa Server Python (Module 1/2) và Firmware ESP32-S3 (Module 3) qua cổng Serial USB (115200) hoặc UDP Port 12347.

- **Định dạng chuẩn:**
  ```text
  [SET_LAMP:<power>:<brightness>:<cct>:<mode>]\n
  ```
- **Quy cách tham số:**
  1. `<power>`: `0` (Tắt / Standby) hoặc `1` (Bật sáng).
  2. `<brightness>`: Số nguyên từ `1` đến `100` (Nếu power=0, độ sáng ép về 0%).
  3. `<cct>`: Số nguyên nhiệt màu Kelvin từ `2700` đến `6500`.
  4. `<mode>`: Số nguyên Index chế độ từ `0` đến `5`.
- **Ví dụ thực tế:**
  - `[SET_LAMP:1:80:5000:0]` $\rightarrow$ Bật đèn, Sáng 80%, Nhiệt màu 5000K, Chế độ Học Tập.
  - `[SET_LAMP:0:0:4000:0]` $\rightarrow$ Tắt đèn (Standby), Sáng 0%.
- **Căn cứ source code:**
  - Phía gửi (Python): `scratch/udp_receiver.py` (dòng 299).
  - Phía nhận (C++): `src/main.cpp` (dòng 981, hàm `process_control_command`).

### 5.2. Khung Truyền Telemetry Cảm Biến Qua Mạng UDP (Port 12346)
Firmware ESP32-S3 phát broadcast gói tin JSON chu kỳ **60ms** qua cổng UDP `12346` để đồng bộ Dashboard Web theo thời gian thực.

- **Cấu trúc JSON bắt buộc:**
  ```json
  {
    "type": "SENSOR_TELEMETRY",
    "bme280": {
      "temp_c": 27.5,
      "humidity_pct": 60.0,
      "pressure_hpa": 1013.2,
      "hardware_online": true
    },
    "bh1750": {
      "lux": 300.0,
      "hardware_online": true
    },
    "vl53l0x": {
      "distance_cm": 45.0,
      "is_user_near": true,
      "hardware_online": true
    },
    "pir": {
      "motion": true,
      "presence": true,
      "session_sec": 120,
      "is_overdue": false
    },
    "speaker": {
      "status": "ONLINE",
      "pin_bclk": 10,
      "pin_lrc": 11,
      "pin_din": 12
    },
    "oled": {
      "status": "ONLINE"
    },
    "mic": {
      "status": "ONLINE",
      "active_listening": true,
      "peak": 120,
      "pin_ws": 5,
      "pin_sck": 4,
      "pin_sd": 6
    }
  }
  ```
- **Căn cứ source code:** `src/sensors_manager.h` (dòng 257–276, hàm `broadcastTelemetry`).

### 5.3. Cấu Trúc Dữ Liệu Lệnh C-Side (`VoiceCommandBatch`)
Sử dụng để bàn giao danh sách hành động từ Module Voice sang Coordinator:
- **Căn cứ:** `components/voice/include/voice_batch.h` và `voice_command.h`.
- **Quy tắc:**
  - Hỗ trợ tối đa 8 hành động liên tiếp (`MAX_ACTIONS_PER_BATCH = 8`).
  - Thuộc tính `ParamType`: `PARAM_TYPE_ABSOLUTE` (Ví dụ: đặt sáng 50%) và `PARAM_TYPE_RELATIVE` (Ví dụ: tăng thêm 20%).
  - Thuộc tính `is_negated`: Đánh dấu `true` nếu câu lệnh chứa từ ngữ phủ định.

### 5.4. Quy Ước Bảng Chế Độ Chiếu Sáng Đồng Bộ (6 Presets)
Cả vi điều khiển và server Python phải dùng chung danh sách **6 Presets**:

```cpp
// Căn cứ: src/main.cpp (dòng 466-473) & scratch/udp_receiver.py (dòng 866-872)
const LampPreset PRESETS[] = {
    {"Hoc Tap",   80, 5000},  // Index 0
    {"Doc Sach",  70, 4000},  // Index 1
    {"May Tinh",  40, 4000},  // Index 2
    {"Thu Gian",  35, 3000},  // Index 3
    {"Ban Dem",   10, 2700},  // Index 4
    {"Thu Cong",  80, 4000}   // Index 5 (Chế độ tự chỉnh tự do)
};
```

### 5.5. Bản Đồ Cổng Giao Tiếp Mạng (Network Port Assignments)

| Cổng (Port) | Giao thức | Hướng truyền dữ liệu | Mục đích nghiệp vụ |
| :---: | :---: | :---: | :--- |
| **`12345`** | UDP | ESP32 $\rightarrow$ Server PC | Truyền luồng âm thanh PCM 16kHz từ Micro INMP441 |
| **`12346`** | UDP | ESP32 $\rightarrow$ Server PC | Truyền telemetry cảm biến JSON thời gian thực (chu kỳ 60ms) |
| **`12347`** | UDP | Server PC $\rightarrow$ ESP32 | Truyền luồng âm thanh Loa MAX98357A & chuỗi lệnh điều khiển `[SET_LAMP:...]` |
| **`8088`**  | HTTP/SSE | Server PC $\rightarrow$ Web Browser | Giao diện Web Dashboard thời gian thực |
| **`11434`** | HTTP | Server PC $\rightarrow$ Ollama | Cổng API suy luận mô hình AI cục bộ Qwen2.5-1.5B |

### 5.6. Phân Vùng Bộ Nhớ Bất Biến NVS (Preferences Persistence)
- **Namespace:** `"smart_lamp"` (`preferences.begin("smart_lamp", false)`)
- **Các khóa cố định:**
  - `"mode"` (int): Mode index ($0 \dots 5$).
  - `"cct"` (int): Nhiệt độ màu Kelvin ($2700 \dots 6500$).
  - `"brightness"` (int): Mức độ sáng ($1 \dots 100$).
- **Quy tắc ghi an toàn:** Chỉ commit NVS khi người dùng **nhấn giữ núm xoay $\ge 1.0\text{s}$ ($1000\text{ms}$)** hoặc khi nhận lệnh điều khiển nguyên tử từ xa. Tuyệt đối không ghi NVS trong ngắt xoay núm vặn.

---

# 6. QUY ƯỚC CẤU HÌNH, LOGGING & XỬ LÝ LỖI [QUY ƯỚC QUAN SÁT ĐƯỢC]

### 6.1. Quy Ước Logging (Ghi Log)
- **Trong C++ Arduino (`src/main.cpp`):**
  - Sử dụng `Serial.printf("[TAG] Nội dung log...\n")`.
  - Phải có tiền tố TAG viết hoa trong ngoặc vuông phản ánh đúng hệ thống con:
    - `[MAX98357A]`, `[INMP441]`, `[ROTARY]`, `[OLED]`, `[I2C]`, `[LAMP CONTROL]`, `[TELEMETRY]`, `[PRESENCE]`, `[AUDIO]`.
- **Trong C ESP-IDF (`components/voice/`):**
  - Sử dụng macro chuẩn: `ESP_LOGI(TAG, ...)`, `ESP_LOGW(TAG, ...)`, `ESP_LOGE(TAG, ...)`.
  - Mỗi file phải có hằng số `static const char *TAG = "TÊN_MODULE";`.
- **Trong Python (`scratch/udp_receiver.py`):**
  - Sử dụng `print(f"[TAG] Nội dung...")`.
  - Các TAG chuẩn quan sát được: `[ACTION DISPATCH SERIAL]`, `[ACTION DISPATCH UDP]`, `[TELEMETRY RECV]`, `[FAST PATH]`, `[OLLAMA]`, `[STATE REVERT]`.

### 6.2. Quy Ước Xử Lý Lỗi & Giới Hạn Biên (Safety Clamping)
- **Kiểm tra giới hạn an toàn:** Trước khi ghi thanh ghi phần cứng, mọi giá trị phải được nắn dòng bằng hàm `constrain()`:
  ```cpp
  g_lamp_brightness = constrain(br, 1, 100);
  g_lamp_cct = constrain(cct, 2700, 6500);
  g_lamp_mode = constrain(md, 0, MODE_COUNT - 1);
  ```
- **Chống treo I2C:** Bắt buộc thiết lập `Wire.setTimeOut(100)` và kiểm tra mã lỗi trả về của `endTransmission()` khi quét bus.
- **Phòng ngừa đứt kết nối Audio DMA:** Mọi thao tác ghi âm thanh I2S phải xóa sạch bộ đệm trước và sau khi phát bằng `i2s_zero_dma_buffer(I2S_NUM_1)`.

---

# 7. VÙNG CẤM THAY ĐỔI TÙY TIỆN (NO-TOUCH ZONES) [QUY ĐỊNH BẮT BUỘC]

Để bảo vệ tính ổn định của toàn dự án, các thành viên **TUYỆT ĐỐI KHÔNG ĐƯỢC PHÉP CHỈNH SỬA TÙY TIỆN** các phần sau:

1. **Không sửa các chân GPIO đã khóa:**
   - I2C: GPIO 8 (SDA), GPIO 9 (SCL).
   - PIR: GPIO 7.
   - Loa I2S: GPIO 10 (BCLK), GPIO 11 (LRC), GPIO 12 (DIN).
   - Mic I2S: GPIO 4 (WS), GPIO 5 (SCK), GPIO 6 (SD).
   - Rotary Encoder: GPIO 2 (CLK), GPIO 3 (DT), GPIO 43 (SW).
   - LED MOSFET: GPIO 13 (Warm), GPIO 1 (Cool).
2. **Không sửa logic trong `src/sensors_manager.h`:**
   - Thuật toán chống nhiễu ToF Anti-Spiking Hysteresis (ngưỡng 3.5cm, 8190, 20 frames dropout).
   - Thuật toán Sensor Fusion (PIR + ToF) với cơ chế Fast Departure 4 giây.
   - Chu kỳ lấy mẫu Fast 60ms và Slow 1000ms.
3. **Không sửa tần số CPU:** Giữ cố định `setCpuFrequencyMhz(160)`. Không tăng lên 240MHz gây quá nhiệt.
4. **Không sửa tần số Timer LEDC:** Giữ cố định `PWM_FREQ = 5000` (5kHz) và `PWM_RES = 10` (10-bit) để chống nhấp nháy mắt và tương thích camera.
5. **Quy định về Module Nguồn Pin & Cảm biến INA219:**
   - Phần cứng thực tế của đèn được trang bị hệ thống nguồn dự phòng độc lập: Khối Pin sạc (Li-ion/LiPo), mạch bảo vệ BMS, mạch chuyển nguồn tự động Power-path UPS (chống sập khi mất điện) và cảm biến đo dòng/áp/công suất **INA219** (I2C Address `0x40`).
   - Module 3 có trách nhiệm lập trình giao tiếp I2C đọc dữ liệu từ INA219 để giám sát dung lượng pin và trạng thái sạc/xả.
   - Khi triển khai code cho INA219, **bắt buộc tuân thủ an toàn bus I2C chung (GPIO 8 & 9, clock 100kHz, timeout 100ms)** để không làm gián đoạn các cảm biến VL53L0X, BME280 và màn hình OLED SSD1306.
6. **Không chạy lệnh `git push`** lên remote repo khi chưa có lệnh trực tiếp từ người dùng.

---

# 8. QUY TRÌNH BUILD, TEST & KIỂM TRA KHI HOÀN THÀNH TASK

Trước khi xác nhận hoàn thành bất kỳ task lập trình nào, người thực hiện phải tuân thủ quy trình kiểm tra sau:

### 8.1. Kiểm Tra Biên Dịch Firmware (C++ PlatformIO)
Firmware chính của dự án được cấu hình trong `platformio.ini`.
- **Lệnh kiểm tra biên dịch (Syntax & Linker Check):**
  ```powershell
  python -m platformio run
  ```
  *(Đảm bảo trả về `SUCCESS` mà không có cảnh báo nghiêm trọng hoặc lỗi thiếu thư viện).*
- **Lệnh nạp code xuống mạch thật (qua cổng COM3):**
  ```powershell
  python -m platformio run --target upload
  # hoặc chạy file tiện ích:
  .\nap_firmware.bat
  ```

### 8.2. Kiểm Tra Mã Nguồn Python & Server Backend
- **Kiểm tra lỗi cú pháp Python:**
  ```powershell
  python -m py_compile scratch/udp_receiver.py
  ```
- **Khởi chạy Server kiểm thử:**
  ```powershell
  .\run_app.bat
  ```
  *(Kiểm tra Web Dashboard tự động mở tại `http://localhost:8088`, các cổng UDP 12345, 12346, 12347 mở thành công).*

### 8.3. Checklist Nghiệm Thu Trước Khi Bàn Giao
- [ ] Code không vi phạm bảng gán chân GPIO phần cứng đã khóa.
- [ ] Không chỉnh sửa file `src/sensors_manager.h`.
- [ ] Đặt tên biến toàn cục tuân thủ tiền tố `g_`, biến tĩnh tuân thủ `s_`.
- [ ] Giao tiếp giữa các module tuân thủ đúng khung truyền `[SET_LAMP:pwr:br:cct:mode]` và JSON Telemetry.
- [ ] Không có lệnh ghi Flash NVS trong các vòng lặp nhanh hoặc ngắt xoay núm vặn.
- [ ] Chạy `git status` xác nhận không có file nhị phân rác hoặc file tạm bị thêm ngoài ý muốn.
- [ ] Tuyệt đối **KHÔNG CHẠY `git push`**.

---

# 9. DANH MỤC CÁC QUYẾT ĐỊNH KỸ THUẬT ĐÃ CHỐT CHÍNH THỨC & TÀI LIỆU DỰ PHÒNG

Dựa trên thẩm định thực tế phần cứng và sự thống nhất kỹ thuật, các điểm mâu thuẫn trước đây đã được **CHỐT PHƯƠNG ÁN CHÍNH THỨC**:

> 📄 **TÀI LIỆU THAM CHIẾU DỰ PHÒNG:**
> Chi tiết phân tích nguyên nhân gốc rễ, rủi ro kỹ thuật và phương án xử lý chuyên sâu của 3 vấn đề then chốt được lưu trữ riêng tại file [`VanDe.md`](file:///c:/Users/tiger/Documents/smart-lamp/VanDe.md). Thành viên trong nhóm có thể tra cứu bất cứ khi nào phát sinh sự cố.

### 9.1. Dải Nhiệt Độ Màu CCT: GHI NHẬN SỐ LIỆU ĐO KIỂM THỰC TẾ 2700K – 6500K
- **Ghi nhận thực nghiệm:** Đo kiểm trên phần cứng thực tế ghi nhận dải LED sử dụng hạt LED Vàng vật lý có lớp phốt-pho phát quang ở bước sóng chuẩn `2700K`. Trong code thực tế, việc đưa về 2700K nhằm loại bỏ vùng chết (Dead Zone) từ 2400K đến 2700K khi vặn núm.
- **Quy tắc đối chiếu & báo cáo:**
  - Trong tài liệu kiến trúc tổng thể (`BaoCaoTongThe.md`), dải CCT trên lý thuyết được xác định là `2400K – 6500K`.
  - Con số `2700K` là kết quả hiệu chỉnh thực nghiệm trên phần cứng hiện hữu. Khi đối chiếu mã nguồn với tài liệu, **bắt buộc phải ghi nhận và báo cáo điểm sai lệch này**, không được tự ý xóa bỏ hay kết luận tài liệu nghiệp vụ là sai.

### 9.2. Cổng Mạng UDP 12347: CHỐT GIỮ NGUYÊN VAI TRÒ NHẬN LỆNH ĐÈN & LOA CỦA `src/main.cpp`
- **Quyết định chốt:** Port UDP `12347` được bảo vệ độc quyền cho **Module 3 (Nhận chuỗi lệnh điều khiển đèn `[SET_LAMP:...]`)** và **Module 1 (Nhận luồng âm thanh phát ra Loa MAX98357A)**.
- **Cảnh báo nghiêm cấm:** Tuyệt đối không được kích hoạt lại task cũ `pc_mic_udp_receiver_task` trong [`components/voice/src/voice_udp.c`](file:///c:/Users/tiger/Documents/smart-lamp/components/voice/src/voice_udp.c) lên port 12347, vì sẽ làm nuốt mất gói tin lệnh khiến đèn bị "điếc lệnh".

### 9.3. Nền Tảng Build Hệ Thống: CHỐT 100% SỬ DỤNG PLATFORMIO
- **Quyết định chốt:** Toàn bộ dự án thống nhất sử dụng **PlatformIO** (`platformio.ini`, framework Arduino + ESP-IDF APIs) làm môi trường build và flash chuẩn (`nap_firmware.bat`).
- **Phân định vai trò:**
  - `src/main.cpp`: Chứa toàn bộ mã nguồn tích hợp thực tế của cả 3 Module.
  - `components/voice/` và `main/main.c`: Được giữ nguyên làm tài liệu tham khảo/prototype lịch sử của Module Voice, không dùng để nạp chính thức.
- **Quy tắc phát triển Module 3:** Lập trình viên Module 3 tiếp tục sử dụng các API C++/Arduino tối ưu (`ledcSetup`, `ledcWrite`, `Preferences`, `attachInterrupt`) trực tiếp trong PlatformIO.

### 9.4. Chân Phần Cứng Loa I2S MAX98357A: CHỐT CHUẨN GPIO 10, 11, 12
- **Quyết định chốt:** Thống nhất toàn bộ dự án tuân theo sơ đồ chân trong [`src/main.cpp`](file:///c:/Users/tiger/Documents/smart-lamp/src/main.cpp) và [`AGENTS.md`](file:///c:/Users/tiger/Documents/smart-lamp/AGENTS.md):
  - Loa MAX98357A: `BCLK = GPIO 10`, `LRC = GPIO 11`, `DIN = GPIO 12`.
  - Giữ an toàn cho I2C Bus (`GPIO 8, 9`) và PIR Motion (`GPIO 7`).
  - Cấu hình cũ (7, 8, 9) trong `voice_config.h` được ghi nhận là lỗi thời và không có hiệu lực thi hành.

---

# 10. HƯỚNG DẪN TRẢ LỜI 8 CÂU HỎI THỰC TẾ KHI PHÁT TRIỂN CODE

Dưới đây là cẩm nang trả lời nhanh cho lập trình viên khi triển khai tính năng mới:

### Câu 1: Khi thêm một tính năng mới, tôi cần đặt file ở đâu?
- **Logic phần cứng / Vi điều khiển tích hợp:** Tạo file `.h` / `.cpp` trong thư mục `src/` và include vào `src/main.cpp`.
- **Logic xử lý âm thanh thuần ESP-IDF:** Tạo file `.c` trong `components/voice/src/` và file `.h` trong `components/voice/include/`, sau đó đăng ký vào `components/voice/CMakeLists.txt`.
- **Logic Web Dashboard, AI NLU hoặc công cụ PC:** Viết trong file `scratch/udp_receiver.py` hoặc tạo module Python mới trong thư mục `scratch/`.
- **Tài liệu hoặc Báo cáo:** Đặt tại thư mục gốc `/` dưới định dạng `.md`.

### Câu 2: Logic xử lý cần viết trong thành phần nào, và logic nào không nên đặt tại đó?
- **Module 1 (`components/voice/`):** Chỉ xử lý thu âm, nhận diện giọng nói, tách lệnh và phát âm thanh. **Không** điều khiển chân PWM của đèn.
- **Module 2 (`src/sensors_manager.h` & Coordinator):** Chỉ xử lý gom trạng thái nguyên tử, lọc phủ định, đọc cảm biến ToF/PIR và hiển thị OLED. **Không** trực tiếp ghi Duty PWM.
- **Module 3 (`src/main.cpp` - LEDC & Power):** Trực tiếp tính toán tỷ lệ CCT, Gamma 2.2, băm xung PWM ra chân GPIO 13 & 1, quản lý nguồn và lưu Flash NVS. **Không** can thiệp thuật toán nhận diện giọng nói.

### Câu 3: Tôi cần đặt tên file, hàm, biến, class và các thành phần khác theo quy ước nào?
- File: `snake_case` cho cả C/C++ và Python.
- Class / Struct: `PascalCase`.
- Biến toàn cục: Bắt buộc có tiền tố `g_` (ví dụ: `g_lamp_brightness`, `g_system_state`).
- Biến tĩnh nội bộ: Bắt buộc có tiền tố `s_` (ví dụ: `s_rotary_fsm_state`, `s_audio_sock`).
- Hằng số / Macro: Chữ hoa toàn bộ kèm tiền tố phân loại (`PIN_`, `PWM_`, `CMD_`, `MODE_`).
- Hàm: `snake_case()` (C/Python) hoặc `camelCase()` cho phương thức của Class.

### Câu 4: Cách gọi hàm, import/export, truyền dữ liệu và sử dụng interface hiện có như thế nào?
- **Đọc cảm biến:** Bắt buộc gọi qua public getter của biến toàn cục `sensors` (`sensors.getDistanceCm()`, `sensors.getLux()`, `sensors.isPresence()`). Tuyệt đối không đọc trực tiếp bus I2C.
- **Truyền lệnh điều khiển đèn:** Đóng gói chuỗi `[SET_LAMP:pwr:br:cct:mode]\n` gửi qua UDP Port 12347 hoặc Serial.
- **Đọc trạng thái đèn:** Đọc các biến `g_lamp_brightness`, `g_lamp_cct`, `g_lamp_mode` đã được cập nhật nguyên tử.

### Câu 5: Những cấu trúc dữ liệu, tên gọi, cấu hình hoặc giao tiếp nào phải giữ thống nhất để tránh làm hỏng module khác?
- Cú pháp và thứ tự 4 tham số trong khung truyền `[SET_LAMP:pwr:br:cct:mode]`.
- Thứ tự và thông số của 6 Presets (0: Học Tập, 1: Đọc Sách, 2: Máy Tính, 3: Thư Giãn, 4: Ban Đêm, 5: Thủ Công).
- Cấu trúc JSON Telemetry của cổng UDP 12346.
- Cấu trúc struct `VoiceCommand` và `VoiceCommandBatch`.
- Các cổng mạng: 12345 (PCM Mic), 12346 (Telemetry), 12347 (Speaker/Control), 8088 (Web UI).

### Câu 6: Những phần nào không được phép thay đổi tùy tiện?
- Bảng phân chân GPIO phần cứng đã khóa trong `AGENTS.md`.
- Thuật toán Anti-spiking Hysteresis và các ngưỡng kẹp khoảng cách trong `src/sensors_manager.h`.
- Tần số vi điều khiển DFS 160MHz (`setCpuFrequencyMhz(160)`).
- Tần số xung PWM 5000Hz Anti-Flicker.
- Lệnh cấm tuyệt đối `git push`.

### Câu 7: Trước khi hoàn thành một task, cần kiểm tra và chạy những lệnh test/build nào?
1. Kiểm tra build firmware: `python -m platformio run`.
2. Kiểm tra syntax Python: `python -m py_compile scratch/udp_receiver.py`.
3. Kiểm tra an toàn Git: `git status` (xác nhận không có file nhị phân rác phát sinh).
4. Xác nhận không chạy lệnh `git push`.

### Câu 8: Khi source code và tài liệu có dấu hiệu mâu thuẫn, cần xử lý như thế nào?
- **Source code KHÔNG CÒN là chân lý tối cao.** Source code có thể chứa mã demo hoặc code chạy thử nghiệm chưa được chuẩn hóa, do đó chỉ đóng vai trò là nguồn đối chiếu (Audit Target).
- **Hành động bắt buộc:** Lập tức báo cáo chi tiết sự bất nhất cho người dùng (vị trí khác, nội dung khác, tại sao khác).
- **Tuyệt đối tuân thủ:** Không tự ý sửa code cho khớp tài liệu, và không tự tiện sửa tài liệu cho khớp code. Chờ người dùng xem xét và ra quyết định chính thức.

---
*(Tài liệu này là quy chuẩn phát triển chính thức của dự án Smart Desk Lamp. Mọi đóng góp mã nguồn mới phải tuân thủ nghiêm ngặt các quy định trên).*
