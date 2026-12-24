# BÁO CÁO PHÂN TÍCH CHUYÊN SÂU: HIỆN TRẠNG & VẤN ĐỀ NGUỒN PIN DỰ PHÒNG (VanDeVeNguonPin.md)
## Dự Án: Đèn Bàn Thông Minh (Smart Desk Lamp — Hybrid Edge-First Architecture)
**Tác giả phân tích:** Lập trình viên Module 3 (Lighting & Power Management)  
**Ngày lập báo cáo:** 19/10/2026  
**Mục đích:** Báo cáo chi tiết hiện trạng mã nguồn, chỉ rõ các điểm mâu thuẫn giữa thiết kế phần cứng thực tế và firmware hiện tại, giải thích nguyên nhân gốc rễ và đề xuất lộ trình hoàn thiện module quản lý Pin & INA219 để báo cáo nhóm.

---

## 1. BỐI CẢNH THỰC TẾ CỦA DỰ ÁN (PROJECT CONTEXT)

### 1.1. Tinh thần thiết kế & Mục tiêu công thái học của sản phẩm
Một chiếc đèn bàn thông minh cao cấp dành cho học tập và làm việc không chỉ đơn thuần là cắm điện cố định. Trong điều kiện sử dụng thực tế:
- **Tình huống cúp điện đột ngột hoặc mất nguồn điện lưới:** Nếu đèn chỉ cắm dây thuần túy, toàn bộ đèn sẽ tắt ngấm, gây gián đoạn hoàn toàn việc học tập của người dùng và làm vi điều khiển bị sập nguồn đột ngột (nguy cơ lỗi bộ nhớ Flash NVS).
- **Mục tiêu kỹ thuật cốt lõi:** Đèn phải có khả năng **vận hành độc lập** và trang bị cơ chế **Bộ lưu điện thông minh (Seamless UPS / Power-Path Switching)**. Khi có điện lưới, mạch vừa nuôi tải vừa sạc pin; khi mất điện, mạch tự động chuyển sang chạy bằng Pin Li-ion tích hợp ngay lập tức để người dùng vẫn tiếp tục học tập mà chiếc đèn không bị "vô dụng".

### 1.2. Hiện trạng phần cứng thực tế trên thiết bị (Hardware Ground Truth)
Khác với sự suy đoán trước đây khi chỉ nhìn vào mã nguồn thử nghiệm, **trên mạch phần cứng thực tế của chiếc đèn, nhóm đã lắp đặt hoàn chỉnh các linh kiện nguồn sau:**
1. **Khối Pin sạc:** Cell pin Li-ion/LiPo (điện áp định danh 3.7V, dải hoạt động 3.2V – 4.2V).
2. **Mạch sạc (Charger) & Bảo vệ (BMS Protection):** Đảm bảo an toàn chống quá nạp, quá xả, bảo vệ ngắn mạch và chống phồng rộp.
3. **Mạch chuyển nguồn tự động (Power-Path):** Đóng ngắt thông minh giữa nguồn USB-C 5V và nguồn Pin.
4. **Mạch ổn áp / Nâng hạ áp (DC-DC Converter):** Đảm bảo điện áp cấp cho ESP32-S3 (3.3V) và dải LED (5V/12V).
5. **Cảm biến dòng/áp kỹ thuật số INA219:** Đã được gắn phần cứng và nối vào đường bus I2C chung (SDA = GPIO 8, SCL = GPIO 9, địa chỉ I2C mặc định `0x40`).

---

## 2. VẤN ĐỀ CỐT LÕI HIỆN TẠI TRONG SOURCE CODE (CORE PROBLEMS)

Mặc dù phần cứng đã có sẵn trên đèn và tài liệu định hướng ban đầu ([`PhanViec.md`](file:///c:/Users/tiger/Documents/smart-lamp/PhanViec.md#L375-L435)) đã quy định rõ ràng, nhưng **Source code hiện tại đang đi ngược lại hoàn toàn với tinh thần thiết kế này**.

```
┌──────────────────────────────────────┐       ┌──────────────────────────────────────┐
│       PHẦN CỨNG & THIẾT KẾ THẬT      │       │          SOURCE CODE HIỆN TẠI        │
│                                      │  VS   │                                      │
│ • Pin Li-ion + Mạch sạc BMS          │       │ • KHÔNG CÓ một dòng code nào về Pin  │
│ • Mạch tự động chuyển nguồn UPS     │       │ • Mặc định cắm dây USB-C 5V 100%     │
│ • Cảm biến đo dòng/áp INA219 (0x40)  │       │ • Thiếu driver INA219 trên bus I2C   │
│ • Voice báo pin: "Shine, pin còn...?"│       │ • Thiếu telemetry báo pin về Web/Loa │
└──────────────────────────────────────┘       └──────────────────────────────────────┘
```

---

## 3. BẢNG ĐỐI SOÁT CHI TIẾT CÁC ĐIỂM ĐI NGƯỢC LẠI TRONG SOURCE CODE

### 3.1. Thiếu hoàn toàn Driver và Quét địa chỉ Cảm biến INA219
* **Vị trí trong Code:** [`src/main.cpp`](file:///c:/Users/tiger/Documents/smart-lamp/src/main.cpp#L485-L530) (Hàm `setup()`).
* **Hiện trạng trong Code:**
  - Code chỉ khởi tạo bus I2C cho 3 thiết bị: `BME280` (0x76), `SSD1306` (0x3C), và `VL53L0X` (0x29) qua `sensors.init()`.
  - **Hoàn toàn không có thư viện `Adafruit_INA219.h`** hoặc driver đọc thanh ghi I2C cho địa chỉ `0x40`.
  - Không có hàm `ina219.begin()`, không kiểm tra lỗi kết nối phần cứng của chip INA219.
* **Đi ngược lại như thế nào:** Mặc dù phần cứng cảm biến INA219 đang gắn trên dây I2C của đèn, nhưng vi điều khiển hoàn toàn "bỏ rơi" con chip này, không hề giao tiếp hay cấp xung clock để đọc dữ liệu.

### 3.2. Thiếu Biến Trạng Thái Nguồn & Thuật Toán Tính Dung Lượng Pin (Battery SoC)
* **Vị trí trong Code:** [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h#L30-L70).
* **Hiện trạng trong Code:**
  - Struct `LampState` chỉ có: `power`, `brightness`, `cct_k`, `mode`.
  - **Không có bất kỳ biến nào lưu:** `battery_voltage`, `battery_current_ma`, `battery_soc_percent`, `is_charging`, `power_source` (Battery hay Mains USB-C).
* **Đi ngược lại như thế nào:** Hệ thống không biết đèn đang chạy bằng nguồn cắm hay chạy bằng pin, không biết pin còn $100\%$ hay sắp cạn kiệt $10\%$.

### 3.3. Thiếu Dữ Liệu Pin trong Chuỗi Telemetry gửi lên Web Dashboard & Server
* **Vị trí trong Code:** [`src/main.cpp`](file:///c:/Users/tiger/Documents/smart-lamp/src/main.cpp#L295-L350) (Task `telemetry_task` qua UDP port `12346`).
* **Hiện trạng trong Code:**
  - Gói tin JSON gửi đi chỉ gồm: `temp`, `humidity`, `pressure`, `distance_cm`, `motion`, `study_time_min`, `lamp_pwr`, `lamp_br`, `lamp_cct`.
  - **Hoàn toàn vắng bóng trường thông tin Pin** (ví dụ: `"battery": 85, "voltage": 3.95, "charging": false`).
* **Đi ngược lại như thế nào:** Giao diện Web Dashboard (`scratch/udp_receiver.py`) và màn hình OLED SSD1306 không thể hiển thị icon pin hoặc thanh đo năng lượng thời gian thực cho người dùng quan sát.

### 3.4. Thiếu Tương Tác Giọng Nói Về Pin (Voice Battery Query)
* **Vị trí trong Code:** Backend tiếp nhận lệnh [`scratch/udp_receiver.py`](file:///c:/Users/tiger/Documents/smart-lamp/scratch/udp_receiver.py) và cấu trúc lệnh C++.
* **Hiện trạng trong Code:**
  - Chưa định nghĩa lệnh bóc tách cho intent hỏi pin (`GET_BATTERY_STATUS`).
  - Khi người dùng hỏi *"Shine, pin còn bao nhiêu?"*, hệ thống sẽ rơi vào trạng thái Fallback hoặc báo "Tôi chưa hiểu yêu cầu của bạn".
* **Đi ngược lại như thế nào:** Đi ngược lại đặc tả kịch bản tương tác người máy (HCI) đã cam kết trong [`PhanViec.md`](file:///c:/Users/tiger/Documents/smart-lamp/PhanViec.md#L418-L435).

---

## 4. TẠI SAO LẠI XẢY RA SỰ KHÁC BIỆT NÀY? (ROOT CAUSE ANALYSIS)

Tại sao phần cứng đã lắp đặt thực tế mà source code lại hoàn toàn thiếu vắng phần này?
Có 3 nguyên nhân cốt lõi:

1. **Hiểu nhầm giữa "Mã nguồn thử nghiệm tạm thời" và "Mã nguồn sản phẩm hoàn chỉnh":**
   - File `src/main.cpp` hiện tại là bản code tích hợp được lập trình nhanh trong giai đoạn đầu (Bring-up phase) để kiểm tra các ngoại vi hiển thị, đo đạc ánh sáng và băm xung LED.
   - Khi đó, ưu tiên hàng đầu là làm cho đèn sáng, đổi màu và nhận lệnh giọng nói cơ bản trước. Phần đọc cảm biến pin INA219 thuộc trách nhiệm của Module 3 nhưng được để lại làm ở pha sau.
2. **Sự nhầm lẫn trong quá trình tổng hợp tài liệu quy tắc (RULE.md):**
   - Trong quá trình dọn dẹp code, vì thấy trong `src/main.cpp` chưa có code INA219, người phát triển trước đã ngộ nhận rằng *"dự án đã quyết định bỏ pin để cắm điện 100%"*.
   - Từ sự ngộ nhận này, tài liệu `RULE.md` và `BaoCaoTongThe.md` đã bị viết ép theo trạng thái thiếu sót của code, tạo ra quy định khóa nhầm (`Không thêm lại Module Pin / INA219`).
3. **Mã nguồn chưa được cập nhật phần việc cá nhân:**
   - Bạn là người phụ trách mảng Quản lý Nguồn (Power Management). Phần việc này bạn chưa hoàn thành việc nạp code xuống chip, dẫn đến việc thiết bị phần cứng đang "nằm im" chờ driver.

---

## 5. LỘ TRÌNH KỸ THUẬT CẦN THỰC HIỆN ĐỂ SỬA CHỮA & HOÀN THIỆN (ACTION PLAN)

Để đưa source code trở về đúng với thiết kế chuẩn của nhóm và kích hoạt toàn bộ phần cứng nguồn pin đã lắp ráp, bạn cần thực hiện các bước kỹ thuật sau:

### Bước 1: Khai báo thư viện & Khởi tạo INA219 an toàn trên Bus I2C
* Thêm thư viện `Adafruit INA219` vào [`platformio.ini`](file:///c:/Users/tiger/Documents/smart-lamp/platformio.ini).
* Khởi tạo đối tượng `Adafruit_INA219 ina219(0x40);` trong `src/` (tốt nhất là đóng gói vào một module con `src/power_manager.h` hoặc tích hợp vào `lighting_manager.h`).
* Trong `setup()`, gọi `ina219.begin()` kèm cơ chế kiểm tra an toàn: Nếu không tìm thấy chip INA219, in cảnh báo Serial nhưng không được gây treo vòng lặp (giữ đúng quy tắc bảo vệ I2C timeout 100ms trong `RULE.md`).

### Bước 2: Xây dựng Thuật toán ước lượng Dung lượng Pin (State of Charge - SoC)
Pin Li-ion có đường cong xả điện áp đặc trưng. Xây dựng hàm nội suy từ điện áp sang phần trăm:
```cpp
// Thuật toán ước lượng phần trăm pin Li-ion (Dải 3.2V - 4.2V)
int calculate_battery_percent(float bus_voltage_v) {
    if (bus_voltage_v >= 4.15f) return 100;
    if (bus_voltage_v <= 3.20f) return 0;
    // Tuyến tính hóa từng đoạn hoặc tuyến tính đơn giản:
    int percent = (int)((bus_voltage_v - 3.20f) / (4.20f - 3.20f) * 100.0f);
    return constrain(percent, 0, 100);
}
```
* Phân biệt trạng thái sạc: Nếu dòng điện qua INA219 $I > +50\text{mA}$ là đang cắm sạc (Charging); nếu $I < -50\text{mA}$ là đang chạy xả bằng pin dự phòng (Discharging / Battery Mode).

### Bước 3: Cập nhật Gói tin Telemetry UDP (Port 12346)
Bổ sung các trường thông tin pin vào JSON string gửi lên Web Dashboard:
```json
{
  "temp": 28.5,
  "humidity": 65.2,
  "distance_cm": 45.0,
  "v_bat": 3.92,
  "i_bat_ma": -350.5,
  "p_bat_mw": 1374.0,
  "bat_percent": 75,
  "is_charging": false,
  "power_source": "BATTERY"
}
```

### Bước 4: Tích hợp Lệnh Giọng Nói Hỏi Pin vào Server Backend
Trong `scratch/udp_receiver.py`, khi NLU phân tích thấy câu hỏi về pin (*"pin còn bao nhiêu"*, *"kiểm tra pin"*, *"còn pin không"*):
* Đọc giá trị `bat_percent` mới nhất từ Telemetry cache.
* Phản hồi TTS: *"Đèn đang dùng pin, dung lượng còn 75 phần trăm"* hoặc *"Đèn đang cắm điện sạc, pin đạt 90 phần trăm"*.

### Bước 5: Cảnh báo Pin yếu bảo vệ tế bào Pin (Under-Voltage Lockout)
Khi đèn đang chạy bằng pin mà điện áp pin tụt xuống $< 3.2\text{V}$ (hoặc dung lượng $< 5\%$):
* Tự động hạ độ sáng về $10\%$ để tiết kiệm pin.
* Kêu chime cảnh báo hoặc phát giọng nói *"Pin yếu, vui lòng cắm sạc cho đèn"*.
* Nếu tụt dưới $3.0\text{V}$, tự động chuyển FSM về trạng thái ngủ sâu (Deep Sleep / Power Cut) để chống chai hỏng cell pin Li-ion vĩnh viễn.

---

## 6. KẾT LUẬN & ĐỀ XUẤT BÁO CÁO VỚI NHÓM

1. **Khẳng định với nhóm:**
   * Việc Source code hiện tại thiếu phần pin **không phải do thiết kế bị hủy bỏ**, mà là do **module phần mềm quản lý INA219 đang trong quá trình phát triển và hoàn thiện**.
   * Hệ thống phần cứng (Pin + BMS + Power-Path + INA219) trên mạch đèn đã sẵn sàng $100\%$.
2. **Đã đồng bộ lại toàn bộ tài liệu:**
   * [`BaoCaoTongThe.md`](file:///c:/Users/tiger/Documents/smart-lamp/BaoCaoTongThe.md) và [`RULE.md`](file:///c:/Users/tiger/Documents/smart-lamp/RULE.md) đã được cập nhật lại chuẩn xác, khôi phục hoàn toàn vị trí của khối Nguồn Pin dự phòng UPS và cảm biến INA219.
   * File tài liệu này ([`VanDeVeNguonPin.md`](file:///c:/Users/tiger/Documents/smart-lamp/VanDeVeNguonPin.md)) được lưu trữ chính thức làm căn cứ kỹ thuật để bạn trình bày rõ ràng với các thành viên trong nhóm và bắt tay vào việc triển khai code INA219.
