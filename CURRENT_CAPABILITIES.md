# 💡 HIỆN TRẠNG & CHỨC NĂNG CỦA MẠCH SMART DESK LAMP (ESP32-S3 SUPERMINI)

> **Vi điều khiển:** ESP32-S3 SuperMini (Xtensa LX7 Dual-Core, chạy ổn định ở `160 MHz`, `4 MB Flash`, `320 KB DRAM`, không PSRAM)  
> **Kiến trúc mạng:** **100% Local LAN / Wi-Fi nội bộ** (tối ưu nhẹ tải cho vi điều khiển, hoạt động độc lập cả khi mất Internet hoặc tắt PC)  
> **Tài nguyên firmware hiện tại:** Flash `50.1%` (`1.05 MB / 2.10 MB app0`) · Static DRAM `42.0%` (`137.6 KB / 327.7 KB`, còn trống `~185.6 KB` cho Heap/Wi-Fi) · `105/105` bài kiểm thử tự động PASS

---

## 1. Sơ đồ Phần cứng & Bảng chân GPIO (Đã khóa kiểm định)

| Phân hệ | Linh kiện | Chân ESP32-S3 / Giao tiếp | Ghi chú kỹ thuật |
| :--- | :--- | :--- | :--- |
| **Bus I2C chung** | BME280, VL53L0X, BH1750, SSD1306, INA219 | **SDA = GPIO 8**, **SCL = GPIO 9** | Khóa cứng `100 kHz`, Timeout `100 ms`, có chu trình 9 xung phục hồi bus khi khởi động |
| **Đèn LED 2 màu** | 2× MOSFET LR7843 (Vàng ấm / Trắng lạnh) | **Warm = GPIO 13**, **Cool = GPIO 1** | PWM siêu âm `20 kHz`, `10-bit` (`0..1023`), chống nhấp nháy camera & không nhiễu micro |
| **Núm xoay vật lý** | Rotary Encoder KY-040 | **CLK = GPIO 2**, **DT = GPIO 3**, **SW = GPIO 43** | Giải mã Ben Buxton Full-Step FSM trong IRAM/DRAM chống dội tuyệt đối |
| **Cảm biến hiện diện** | PIR (HC-SR501 / Mini PIR) | **OUT = GPIO 7** | Digital Input, kết hợp ToF tạo Presence Fusion |
| **Loa I2S** | MAX98357A 3W Mono (`I2S_NUM_1`) | **BCLK = GPIO 10**, **LRC = GPIO 11**, **DIN = GPIO 12** | GAIN nối GND (`12 dB`), `16 kHz 16-bit`, tự dừng I2S khi rỗi triệt tiêu tiếng rít |
| **Micro I2S** | INMP441 MEMS (`I2S_NUM_0`) | **WS = GPIO 4**, **SCK = GPIO 5**, **SD = GPIO 6** | Task Core 1 Priority 1, nhường CPU `4 ms`/block, lọc DSP 6 tầng + VAD |

**Địa chỉ I2C trên bus chung (`GPIO 8/9`):**
- `0x3C` (hoặc `0x3D`): Màn hình OLED `0.96"` SSD1306 (`128×64` đơn sắc)
- `0x29`: Cảm biến khoảng cách Laser ToF VL53L0X
- `0x76` / `0x77`: Cảm biến môi trường BME280 (nhiệt độ, độ ẩm, áp suất)
- `0x23`: Cảm biến cường độ ánh sáng BH1750 (Lux)
- `0x40..0x4F` (tự dò): Cảm biến dòng/áp pin INA219

---

## 2. Hệ thống Chiếu sáng & Điều khiển Vật lý (`LightingManager`)

- **Điều chỉnh ánh sáng mượt chuẩn mắt người:**
  - Độ sáng `0–100%` áp dụng đường cong quang học **Gamma 2.2** và bù vùng chết MOSFET (`PWM_MIN_DUTY = 80`) giúp nấc sáng thấp không bị gắt hay tắt đột ngột.
  - Phối trộn nhiệt độ màu **CCT liên tục từ `2700K` (vàng ấm) đến `6500K` (trắng lạnh)**.
- **6 chế độ chiếu sáng cài sẵn (Presets):**
  1. `Hoc Tap` — `80%`, `5000K`
  2. `Doc Sach` — `70%`, `4000K`
  3. `May Tinh` — `40%`, `4000K`
  4. `Thu Gian` — `35%`, `3000K`
  5. `Ban Dem` — `10%`, `2700K`
  6. `Thu Cong` — giữ tùy chỉnh người dùng
- **Lưu trữ bền vững trên Flash NVS (`smart_lamp`):** Tự nhớ độ sáng, CCT và chế độ sau khi tắt nguồn / mất điện.
- **Toàn bộ thao tác trên núm xoay KY-040:**
  - **Xoay ở màn hình chính:** Chỉnh nhanh độ sáng từng bước `±5%` (đang tắt mà xoay thuận chiều tự bật ở `5%`).
  - **Bấm 1 lần (Single Click):** Bật / Tắt đèn (khi đang ở màn hình QR thì thoát ngay về màn hình chính; khi đang trong Menu thì chuyển mục `Độ sáng → Nhiệt màu → Chế độ`).
  - **Bấm đúp 2 lần nhanh (Double Click trong `380 ms`):** Mở màn hình **mã QR thông minh 2 chế độ** trên OLED.
  - **Nhấn giữ `1 giây` (Long Press):** Mở Menu cài đặt trên OLED; nhấn giữ `1 giây` lần nữa trong Menu để **lưu NVS** và thoát.
  - **Nhấn giữ `3 giây` (Very Long Press):** Hiệu chuẩn nhanh mức pin về `100%` (reset bộ đếm xả Coulomb Counter).

---

## 3. Màn hình OLED SSD1306 (128×64) — Ổn định & QR 2 Chế độ (`oled_dashboard.h`)

- **Giao diện Dashboard chính (không popup che màn hình, chống nhảy dòng):**
  - **Thanh Header (`y = 0`):** Chia khoảng cách cân đối 5 cụm: `% Độ sáng`, trạng thái `Wi-Fi` (`W`/`!`), trạng thái Audio (`M`/`S`), `Nhiệt màu (vd: 4.0k)`, biểu tượng nguồn + **icon pin đặt sát phần trăm pin (`2 px`)**.
  - **Dòng 1 (`y = 12`):** Nhiệt độ (`°C`), độ ẩm (`%`), độ sáng môi trường (`Lux`).
  - **Dòng 2 (`y = 23`):** Khoảng cách ngồi (`cm`) + nhãn đánh giá tư thế (`[CUI SAT!]`, `[CHUAN]`, `[NGOI XA]`, `[ROI BAN]`).
  - **Dòng 3 (`y = 34`):** Trạng thái chuyển động PIR & hiện diện (`CO NGUOI` / `TRONG`).
  - **Dòng 4–5 (`y = 45..63`):** Bộ đếm thời gian phiên học + **thanh tiến độ 45 phút cố định tại Page 7**.
- **Màn hình 1 mã QR duy nhất thông minh (`src/ui/wifi_qr_bitmap.h` — `0 byte DRAM`, `0% CPU`):**
  - Luôn hiển thị **1 mã QR Wi-Fi chuẩn duy nhất** (`SmartLamp-AI` / `12345678`) giúp **100% điện thoại Android & iOS tự động kết nối ngay không cần vào Cài đặt Wi-Fi** (loại bỏ lỗi điện thoại không phân giải được `.local` mDNS).
  - Ngay khi quét, Captive Portal DNS tự bung trang web và **ESP32 tự rẽ nhánh theo trạng thái Wi-Fi của đèn**:
    - Đèn **chưa có Wi-Fi nhà** (`SETUP QR`): mở thẳng trang `/wifi` để chọn & nạp Wi-Fi.
    - Đèn **đã có Wi-Fi nhà** (`WIFI OK` + hiện kèm IP số LAN trên OLED): giữ nguyên Wi-Fi nhà và mở thẳng trang `/` điều khiển đèn & xem thông số cảm biến (không bắt nạp lại Wi-Fi).
  - Giữ cố định màn hình QR cho tới khi người dùng **bấm nút xoay 1 lần** để quay về màn hình thông số chính (khóa xoay núm và nhấn giữ khi đang hiện QR để tránh chỉnh đèn nhầm).
- **Kiến trúc khởi động ổn định nguồn & chống giật/tắt đen OLED:**
  - **Khởi động giữ màn Chào ổn định mạch:** Sáng ngay màn hình chào `SMART DESK LAMP / CHAO BAN!` sau `400 ms` → giữ yên màn hình chào trong lúc Wi-Fi kết nối + Loa phát chuông & lời chào AI + tái neo OLED sạch sau xung dòng → khởi tạo cảm biến trên bus yên tĩnh & giữ màn chào thêm `1.8 giây` làm ấm hội tụ số liệu → chuyển mượt thẳng vào Dashboard thông số chuẩn.
  - Thay thế hoàn toàn `Adafruit_SSD1306::display()` bằng `atomic_display_flush()` ở **Page Addressing Mode** (`0x20 0x02`) kết hợp `enforce_hardware_shield()` có kèm bật lại **Charge Pump (`0x8D 0x14`)** trong 1 phiên I2C nguyên tử duy nhất (nếu gặp sụt áp/nhiễu làm đen màn hình thì tự bật sáng lại ngay sau `0.3s`).
  - Giới hạn công suất phát Wi-Fi ở `WIFI_POWER_8_5dBm` và tắt `setAutoReconnect(false)` chống sụt áp đường `3.3V` trên breadboard.
  - Tần số làm tươi thích ứng: `100 ms` khi đang xoay/thao tác, `300 ms` khi nhàn rỗi (nhường băng thông I2C 100kHz cho VL53L0X).

---

## 4. Cảm biến & Phản xạ Thông minh 100% Cục bộ (`sensors_manager.h`, `offline_reflex.h`)

- **Cảm biến khoảng cách Laser VL53L0X (`0x29`):**
  - Hồ sơ chuẩn bàn học (`50 ms` timing budget, `3.5–120 cm`), lọc mượt EMA (`0.60` mới + `0.40` cũ).
  - Chống nhiễu giả `1.0 cm` bằng bộ đếm xác nhận `3 khung hình liên tiếp` (`m_consecutive_close`) trước khi kẹp cực cận; giữ giá trị cũ `< 6 khung` khi dropout thoáng qua rồi mới trượt về `120 cm`.
  - **Tự phục hồi 2 tầng + giãn nhịp bảo vệ bus I2C (`5 giây` backoff):** Tầng 1 (3 lần timeout) xóa cờ ngắt & khởi động lại đo liên tục; Tầng 2 (6 lần timeout) soft-reset `0xBF` + tái khởi tạo `m_tof.init()`. Nếu cảm biến đang lỏng dây/lỗi `Error -1`, tự giãn nhịp thử lại mỗi `5 giây` để không làm nghẽn bus I2C của OLED và tự nhả kẹt `1.0 cm` (tránh kêu còi giả).
- **Hợp nhất hiện diện (Presence Fusion) & Bộ đếm học tập:**
  - Kết hợp PIR (`GPIO 7`) + ToF để xác định chính xác người đang ngồi học, giữ trạng thái khi ngồi yên đọc sách, và kết thúc phiên nhanh khi rời bàn.
- **3 Phản xạ tự động Edge-First chạy thẳng trên ESP32 (không cần Internet hay PC):**
  1. **Cảnh báo cúi sát màn hình/vở:** Nếu khoảng cách `< 25 cm` liên tục `> 3 giây` → phát chuông nhắc nhẹ dòng thấp (`amplitude <= 0.08`) mỗi `10 giây` và hiện `[CUI SAT!]` trên OLED.
  2. **Cảnh báo học quá 45 phút:** Khi vượt `45 phút` liên tục → phát giai điệu 3 nốt nhắc nghỉ mắt (`amplitude <= 0.15`) mỗi `2 phút`.
  3. **Tự động bật đèn khi vào bàn trong phòng tối:** Khi mới phát hiện người ngồi vào bàn và độ rọi `< 50 Lux` trong lúc đèn đang tắt → tự bật chế độ học (`80%`, `4000K`) kèm 1 tiếng bíp nhẹ an toàn nguồn.

---

## 5. Cấu hình Wi-Fi (Captive Portal) & Web App Điều khiển Local LAN

- **Cổng cấu hình Wi-Fi thông minh & tự rẽ nhánh 1-QR (`/wifi`, `src/network/captive_portal.h`):**
  - Tự rẽ nhánh thông minh tại Captive Portal: nếu đèn **đã kết nối Wi-Fi nhà** (`WL_CONNECTED`) thì tự chuyển thẳng sang trang điều khiển & xem thông số (`/`), còn **chưa có Wi-Fi nhà** mới mở trang nạp Wi-Fi (`/wifi`).
  - Tự bật DNS Captive Portal khi mở QR cấu hình ở chế độ SoftAP (`SmartLamp-AI` / `192.168.4.1`).
  - Quét danh sách Wi-Fi xung quanh theo cơ chế **bất đồng bộ (non-blocking)** không làm treo vòng lặp chính hay OLED.
  - **Kiểm tra kết nối Wi-Fi thực tế trước khi lưu NVS:** Khi nhập SSID/Mật khẩu, giao diện thăm dò `GET /api/wifi/status` cho đến khi ESP32 thật sự nhận IP (`WL_CONNECTED`).
    - Nếu **sai mật khẩu / mật khẩu `< 8` ký tự / quá thời gian**: báo lỗi đỏ rõ ràng, giữ nguyên Wi-Fi cũ và mở lại nút gửi để nhập lại.
    - Nếu **thành công**: lưu vào NVS, đăng ký lại mDNS `http://smartlamp.local`, hiển thị link/IP LAN để copy và tự chuyển hướng sang trang điều khiển đèn `/` sau `3 giây`.
  - Có nút **"Bỏ qua → Điều khiển đèn ngay"** để điều khiển trực tiếp ngay cả khi chưa nạp Wi-Fi nhà.
- **Giao diện Web điều khiển đèn tích hợp (`/`, cổng `80`, `src/embedded_web_server.h`):**
  - Truy cập qua `http://smartlamp.local` hoặc IP LAN của đèn trên cùng mạng Wi-Fi nhà (không cần dùng Wi-Fi `SmartLamp-AI` nữa), hoặc `http://192.168.4.1` khi kết nối trực tiếp AP.
  - **Điều khiển đầy đủ:** Công tắc Bật/Tắt, thanh trượt Độ sáng (`0–100%`), thanh trượt Nhiệt màu (`2700K–6500K`), 6 nút Chế độ Preset.
  - **Đồng bộ 2 chiều thời gian thực (`500 ms`):** Xoay núm vật lý trên đèn sẽ cập nhật ngay trên giao diện Web và ngược lại.
  - **Hiển thị trực tiếp toàn bộ thông số mạch:** Khoảng cách + tư thế, Nhiệt độ, Độ ẩm, Ánh sáng (Lux), PIR + thời gian học, Pin (`%`, điện áp `V`, dòng `mA`, nguồn cấp), thông tin Wi-Fi/IP LAN và nút `⚙️ Wi-Fi` để đổi mạng bất cứ lúc nào.
- **Tối ưu tải mạng & Chống đứng hình 1.32s:**
  - Mặc định `g_server_ip = 0.0.0.0`: khi không chạy PC Server, ESP32 **không spam gói UDP** ra IP chết nên loại bỏ hoàn toàn hiện tượng treo ARP `1.32s` của LwIP.

---

## 6. Quản lý Nguồn Pin UPS 2 Cell 18650 & INA219 (`power_manager.h`)

- Hỗ trợ cụm pin 2 cell song song `1S2P` Panasonic NCR18650B (hiệu chuẩn dung lượng thực `5300 mAh`).
- Tự động dò chip INA219 trên dải `0x40..0x4F` (tự phục hồi kết nối lại mỗi `10 giây` nếu mất giao tiếp; chạy chế độ dự phòng USB-C sạch nếu không gắn mạch INA219).
- Phân biệt chính xác **4 trạng thái nguồn** dựa theo ngưỡng điện áp và USB CDC:
  1. Đang sạc pin qua mạch sạc riêng (`<= 4.73V`).
  2. Đang chạy bằng Pin UPS độc lập (`4.74V..4.88V`).
  3. Sạc qua mạch sạc đã đầy bão hòa `100%`.
  4. Cấp nguồn trực tiếp qua cổng USB ESP32 (`>= 4.90V`, Pass-Through).
- **Coulomb Counter tích phân dòng điện** có hiệu chỉnh hiệu suất mạch Boost (`1.54×`) và lưu Flash NVS mỗi khi thay đổi `1%` để bảo vệ tuổi thọ Flash.
- **Bảo vệ xả sâu (UVLO):** Pin `< 10%` tự giới hạn độ sáng tối đa `20%`; pin `< 2%` tự ngắt đèn bảo vệ pin.

---

## 7. Âm thanh I2S & Kết nối PC AI Server (Tùy chọn mở rộng qua LAN)

- **Loa MAX98357A (`I2S_NUM_1`):**
  - Phát chuông khởi động 4 nốt + câu chào tiếng Việt AI lưu trong `PROGMEM`.
  - Bộ tổng hợp sóng sin `play_tone()` có cửa sổ Attack/Decay chống tiếng nổ tách; tự tắt I2S khi rỗi để triệt tiêu tiếng rít nền `16 kHz` và bảo vệ khung hình OLED; dùng timeout hữu hạn tránh Watchdog Reset.
  - Hỗ trợ nhận luồng giọng nói AI streaming qua Serial (`[VOICE_START:...]`) hoặc UDP cổng `12347`.
- **Micro INMP441 (`I2S_NUM_0`):**
  - Lọc số 6 tầng (khử DC, khuếch đại, lọc trung vị 3 điểm chống xung MOSFET, LPF `3.5 kHz`, 2 bộ lọc Notch `4 kHz`/`8 kHz`) + phát hiện giọng nói VAD.
  - Chỉ gửi gói âm thanh UDP (cổng `12345`) khi đã ghép nối với PC Server.
- **Tự tìm kiếm PC Server 1-Click (`lan_discovery.h`, `server/app.py`):**
  - PC Server gửi gói `[SHINE_DISCOVER]` tới cả `255.255.255.255` và broadcast subnet cục bộ (`<subnet>.255`) trên UDP `12346` (tương thích máy Windows nhiều card mạng).
  - ESP32 tự gắn `g_server_ip` và trả về `[SHINE_ACK:...]` để bật luồng telemetry/audio hai chiều.

---

## 8. Lệnh Serial Chẩn đoán & Quy trình Kiểm thử Tự động

- **Các lệnh hỗ trợ qua cổng Serial (`115200 baud`, non-blocking):**
  - `[SET_LAMP:pwr:br:cct:mode]` — Điều khiển trạng thái đèn trực tiếp.
  - `SHOW_QR` / `HIDE_QR` — Mở / đóng màn hình QR trên OLED từ máy tính.
  - `CAPTURE_OLED` / `RESET_OLED` — Xuất ảnh khung hình OLED (`1024 byte`) hoặc tái khởi tạo SSD1306.
  - `PLAY_CHIME` / `TEST_VOICE` / `CHECK_MIC` — Kiểm tra loa, lời chào AI và tín hiệu micro.
  - `[ENTER_BOOTLOADER]` — Khởi động lại mạch sạch.
- **3 Cổng kiểm định chất lượng bắt buộc (Quality Gates):**
  1. **Gate 1 — Tích hợp chân, bus & chống nhiễu chéo:** `python tests/run_all_tests.py` (`12` bộ test / `105` test cases).
  2. **Gate 2 — Ngân sách bộ nhớ ESP32-S3:** `python -m platformio run` (kiểm soát Static DRAM `< 60%`, Flash `< 85%`).
  3. **Gate 3 — Kiểm định phần cứng sống sau nạp (`COM3`):** `python tests/verify_hardware_post_flash.py` (tự kiểm tra VL53L0X, BME280, PIR, INA219 và 3 khung hình OLED sống).
