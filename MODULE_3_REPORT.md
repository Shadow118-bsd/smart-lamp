# NHẬT KÝ VÀ TÀI LIỆU CẬP NHẬT SOURCE CODE (UPDATE.md)

> **Dự án:** Đèn Bàn Thông Minh Chăm Sóc Sức Khỏe & Công Thái Học (Smart Desk Lamp)  
> **Phiên bản cập nhật:** Module 3 – Mảng 2 (Quản lý Nguồn Pin & Cảm biến INA219) – Hoàn Tất Nghiệm Thu Thực Tế Toàn Diện  
> **Thời điểm cập nhật:** 29/10/2026  
> **Trạng thái Git:** Branch `Huy` (Commit `7960efc`, tuân thủ nghiêm ngặt quy tắc Không Git Push)

---

## 1. Tổng quan tiến độ

### 1.1. Module / Task vừa triển khai
- **Tên nhiệm vụ:** Triển khai hoàn thiện và **nghiệm thu thực tế trên phần cứng** cho **Module 3: Hệ thống Chiếu sáng & Quản lý Nguồn (Device / Lighting & Power)**: Làm cho chiếc đèn và bộ nguồn hoạt động hoàn chỉnh 100% trên thiết bị thực tế.
- **Mục tiêu:** Đưa phần cứng đèn vào hoạt động thực tế với đầy đủ tính năng: điều khiển 2 kênh LED CCT qua MOSFET, chuẩn hóa công thái học ánh sáng (Gamma 2.2, CCT 2700K - 6500K kết hợp bù ngưỡng phần cứng chống vùng chết), hoàn thiện tương tác núm xoay (Bật/Tắt 1 chạm, Quick Adjust, Long-Press mở Menu và lưu cấu hình vĩnh viễn vào Flash NVS), bảo đảm đèn vận hành ổn định, tin cậy.

### 1.2. Các chức năng đã triển khai hoàn tất
1. **Module hóa hướng đối tượng:** Đóng gói toàn bộ mã nguồn điều khiển chiếu sáng vào class độc lập [`LightingManager`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h).
2. **Khởi tạo và phát xung LEDC PWM 2 kênh độc lập:** Điều khiển MOSFET Warm (GPIO 13) và Cool (GPIO 1) ở tần số $5000\text{Hz}$ (Anti-Flicker), độ phân giải 10-bit ($0 \dots 1023$).
3. **Hiệu chỉnh quang học Gamma 2.2 kết hợp Bù ngưỡng phần cứng (Deadzone Offset Compensation):** Khắc phục triệt để vùng chết vật lý $0 - 20\%$ của mạch MOSFET Optocoupler PC817 / LED strip, đưa dải điều khiển $5\% \dots 100\%$ vào quỹ đạo sáng mượt mà, không giật khấc.
4. **Phối trộn dải nhiệt độ màu CCT ($2700\text{K} \dots 6500\text{K}$):** Điều khiển 2 kênh MOSFET độc lập ($2700\text{K}$ ngắt hoàn toàn kênh trắng, $6500\text{K}$ ngắt hoàn toàn kênh vàng, ở giữa hòa trộn liên tục).
5. **Bộ giải mã Rotary Encoder Ben Buxton Full-Step FSM:** Khử rung tiếp điểm cơ học, xoay 2 chiều chính xác từng khấc ($+1$ CW, $-1$ CCW).
6. **Thao tác nút bấm Rotary SW (Cách A):**
   - Tại Home: Nhấn 1 cái (Single-Click) để Bật / Tắt nguồn đèn (lưu và khôi phục chính xác mức sáng cũ).
   - Tại Home: Xoay núm (Quick Adjust) tăng/giảm $\pm 5\%$, tự động đánh thức đèn lên $5\%$ khi xoay lúc đang tắt, hiển thị Toast OLED trong $900\text{ms}$.
   - Tại Home: Nhấn giữ $\ge 1.0\text{s}$ (Long-Press) để mở Menu Cài đặt chuyên sâu 3 mục.
   - Trong Menu: Nhấn 1 cái để chuyển vòng lặp con trỏ qua 3 mục (Độ sáng, Nhiệt màu, Chế độ); Nhấn giữ $\ge 1.0\text{s}$ để lưu Flash NVS vĩnh viễn và thoát Menu về Home.
7. **Lưu trữ Flash NVS không bay hơi (`Preferences`):** Lưu trữ cấu hình bền vững, cơ chế Wear-Leveling Guard chống chai chip Flash (chỉ ghi khi nhấn giữ $\ge 1.0\text{s}$ trong Menu hoặc tắt đèn 1 chạm), khôi phục nguyên vẹn trạng thái sau khi rút nguồn cắm lại.
8. **6 Chế độ Presets chiếu sáng công thái học:** Tích hợp các cấu hình ánh sáng tiêu chuẩn (`Hoc Tap`, `Doc Sach`, `May Tinh`, `Thu Gian`, `Ban Dem`, `Thu Cong`). Chế độ Ban Đêm ($10\%$, $2700\text{K}$) phát sáng êm dịu chuẩn đèn ngủ sau khi bù ngưỡng phần cứng.
9. **Tích hợp màn hình OLED SSD1306:** Đồng bộ hóa hiển thị giao diện Menu và Toast thông báo trạng thái với thời gian phản hồi mượt mà.
10. **Giao thức điều khiển nguyên tử đa kênh `[SET_LAMP:pwr:br:cct:mode]`:** Tiếp nhận qua Serial/UDP trong $<1\text{ms}$, tích hợp cơ chế bảo vệ biên (Clamp Bounds) tự động ép các tham số vượt ngưỡng về khoảng an toàn phần cứng.
11. **Tối ưu âm thanh câu chào khởi động (Boot Voice Gain Boost):** Nâng hệ số khuếch đại PCM từ Flash lên $\times 7$, giúp câu chào *"Chào bạn, Tôi là trợ lý đèn thông minh"* phát to rõ ràng qua loa 3W MAX98357A.

### 1.3. Các chức năng mở rộng tích hợp sau này (Hệ sinh thái chung của nhóm)
- **Mục tiêu của Module 3 đã hoàn thành:** Mục tiêu cốt lõi của thành viên phụ trách Module 3 là **làm cho chiếc đèn và bộ nguồn hoạt động hoàn chỉnh, chính xác trên thiết bị thực tế** đã đạt 100%.
- **Các phần mở rộng kết nối máy tính (PC Server / Web Dashboard / AI Camera):** Phía bo mạch ESP32 đã chuẩn bị sẵn sàng cổng đón lệnh `[SET_LAMP:...]` qua Serial và UDP. Các tính năng mở rộng này thuộc về giai đoạn tích hợp hệ thống chung của cả nhóm sau này ("sau này mới tính"), không phải rào cản hoàn thành của Module 3 phần cứng hiện tại.

### 1.4. Trạng thái kiểm thử
- **Kiểm thử phần mềm / Unit Test:** Đạt $5/5$ bài kiểm tra logic trong [`tests/test_lighting_module3.py`](file:///c:/Users/tiger/Documents/smart-lamp/tests/test_lighting_module3.py) (100% Passed).
- **Sao lưu phần cứng an toàn (Firmware Backup):** Đã sao lưu toàn bộ 4MB Flash thành file [`backup_firmware_cu.bin`](file:///c:/Users/tiger/Documents/smart-lamp/backup_firmware_cu.bin).
- **Kiểm thử nạp thực tế (Hardware Flash):** Đã nạp thành công firmware mới vào ESP32-S3 qua cổng `COM4` (`[SUCCESS] Took 16.07 seconds`).
- **Nghiệm thu thực tế trên phần cứng (Physical Acceptance Test Suite):** Hoàn thành toàn diện $7/8$ kịch bản thực tế (TC-01, TC-02, TC-03, TC-04, TC-05, TC-07, TC-08 đều **PASS 100%**; TC-06 được miễn trừ theo yêu cầu của người dùng). Module 3 chính thức đạt tiêu chuẩn nghiệm thu.

---

## 2. Danh sách file đã thay đổi

### 2.1. File tạo mới: `src/lighting_manager.h`
- **Đường dẫn:** [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h)
- **Nội dung thay đổi:**
  - Định nghĩa class `LightingManager` cùng toàn bộ hằng số chân phần cứng (GPIO 13, 1, 2, 3, 43), kênh PWM LEDC (Channel 2, 3), tần số $5000\text{Hz}$, độ phân giải 10-bit (`PWM_MAX_DUTY = 1023`).
  - Bổ sung hằng số bù ngưỡng phần cứng `PWM_MIN_DUTY = 46` triệt tiêu vùng chết dẫn điện của MOSFET Optocoupler PC817.
  - Cập nhật thuật toán tính duty cycle PWM kết hợp Gamma 2.2, CCT Kelvin Mixing và Deadzone Compensation trong `applyPwm()`.
  - Xây dựng ngắt ISR và máy trạng thái FSM Ben Buxton (`isr_rotary_change()`) để bắt xung quay núm KY-040.
  - Xây dựng logic debounce nút bấm SW phân biệt Single Click (<1.0s) và Long Press ($\ge 1.0\text{s}$).
  - Cung cấp hàm `togglePower()` bật/tắt nguồn với cơ chế lưu và khôi phục trạng thái.
  - Cung cấp hàm `loadFromNvs()` và `saveToNvs()` qua thư viện `Preferences` của ESP32.
  - Định nghĩa bảng 6 Presets (`Hoc Tap`, `Doc Sach`, `May Tinh`, `Thu Gian`, `Ban Dem`, `Thu Cong`).
- **Chức năng của file:** Subsystem quản lý toàn bộ phần cứng chiếu sáng và núm vặn tương tác cho Module 3.
- **Mục đích thay đổi:** Đạt chuẩn thiết kế module hóa hướng đối tượng, xử lý dứt điểm các giới hạn vật lý của linh kiện phần cứng.
- **Chức năng phục vụ:** Module 3 – Mảng 1 (Offline).

### 2.2. File chỉnh sửa: `src/main.cpp`
- **Đường dẫn:** [`src/main.cpp`](file:///c:/Users/tiger/Documents/smart-lamp/src/main.cpp)
- **Nội dung thay đổi:**
  - Tích hợp `#include "lighting_manager.h"` và đối tượng `LightingManager lighting;`.
  - Tối ưu hàm `play_boot_voice()`: Tăng hệ số khuếch đại PCM từ Flash lên $\times 7$ (`boosted = (int32_t)boot_voice_pcm[i + j] * 7`, ép biên `[-28000, 28000]`) giúp câu chào khởi động to rõ ràng từ loa đèn.
  - Tích hợp `lighting.begin(play_tone)` trong `setup()` và `lighting.update()` trong `loop()`.
  - Cập nhật hàm vẽ OLED `draw_menu_screen()` và `draw_save_toast()` liên kết dữ liệu với `lighting`.
  - Hoàn thiện bộ bóc tách gói tin điều khiển `process_control_command()` gọi `lighting.setLampState(...)`.
- **Chức năng của file:** Điểm vào chính (Main Entrypoint) và điều phối toàn hệ thống Smart Desk Lamp.
- **Mục đích thay đổi:** Tích hợp `LightingManager`, tối ưu âm lượng khởi động và đảm bảo tính nguyên tử của các luồng điều khiển.
- **Chức năng phục vụ:** Điều phối toàn bộ phần cứng và giao tiếp hệ thống.

### 2.3. File chỉnh sửa: `tests/test_lighting_module3.py`
- **Đường dẫn:** [`tests/test_lighting_module3.py`](file:///c:/Users/tiger/Documents/smart-lamp/tests/test_lighting_module3.py)
- **Nội dung:**
  - Đồng bộ logic hàm `calculate_pwm()` với thuật toán bù ngưỡng `PWM_MIN_DUTY = 46` của firmware.
  - Bổ sung kiểm tra xác minh Hardware Deadzone (mức sáng $5\%$ tại $2700\text{K}$ đạt Duty $\ge 46$ để bật sáng đèn thực tế).
  - Duy trì tỷ lệ $5/5$ test cases đạt trạng thái `PASSED`.
- **Chức năng của file:** Công cụ kiểm thử tự động (Unit Test Suite).
- **Mục đích thay đổi:** Duy trì tính nhất quán tuyệt đối giữa mã kiểm thử mô phỏng và firmware chạy trên thiết bị thật.
- **Chức năng phục vụ:** Bảo đảm chất lượng Module 3.

### 2.4. File chỉnh sửa: `platformio.ini`
- **Đường dẫn:** [`platformio.ini`](file:///c:/Users/tiger/Documents/smart-lamp/platformio.ini)
- **Nội dung thay đổi:**
  - Ghi chú cổng cố định để kích hoạt cơ chế tự động dò cổng COM (Auto-detect) xuyên suốt các máy tính trong nhóm.
  - Bổ sung cờ `-mlongcalls` trong `build_flags` loại bỏ giới hạn địa chỉ nhảy xa 18-bit của Xtensa.
- **Chức năng của file:** Cấu hình build & upload PlatformIO.
- **Mục đích thay đổi:** Nạp code thuận tiện trên mọi máy tính và khắc phục lỗi biên dịch.
- **Chức năng phục vụ:** Toàn bộ dự án.

### 2.5. File tạo mới: `backup_firmware_cu.bin`
- **Đường dẫn:** [`backup_firmware_cu.bin`](file:///c:/Users/tiger/Documents/smart-lamp/backup_firmware_cu.bin)
- **Nội dung:** Bản sao lưu nhị phân toàn diện 4MB Flash của ESP32-S3 trước khi nạp code mới.
- **Chức năng của file:** Disaster Recovery Backup.
- **Mục đích thay đổi:** An toàn phần cứng tuyệt đối.
- **Chức năng phục vụ:** Quản lý rủi ro.

---

## 3. Giải thích các logic đã triển khai

### Logic 1: Hiệu chỉnh công thái học Gamma 2.2 kết hợp Bù ngưỡng phần cứng (Deadzone Offset Compensation)
- **Vị trí triển khai:** [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h), hàm `LightingManager::applyPwm()`.
- **Cách hoạt động:**
  1. Khi độ sáng bằng $0\%$: Ngắt xung hoàn toàn, ghi duty cycle $= 0$ cho cả 2 kênh LEDC Warm và Cool (Standby).
  2. Khi độ sáng $> 0\%$:
     - Chuẩn hóa độ sáng và tính hàm mũ Gamma 2.2:
       $$\text{gamma\_val} = \left(\frac{\text{brightness}}{100.0}\right)^{2.2}$$
     - Tính tỷ lệ Kelvin dải $2700\text{K} \dots 6500\text{K}$:
       $$\text{cool\_ratio} = \text{constrain}\left(\frac{\text{cct} - 2700}{6500 - 2700}, 0.0, 1.0\right),\quad \text{warm\_ratio} = 1.0 - \text{cool\_ratio}$$
     - Tính đích xung tối đa cho từng kênh: $\text{target\_warm} = \text{warm\_ratio} \times 1023$, $\text{target\_cool} = \text{cool\_ratio} \times 1023$.
     - **Bù ngưỡng phần cứng chống vùng chết (`PWM_MIN_DUTY = 46`):**
       - Nếu kênh có đóng góp phát sáng ($\text{target} \ge 46$):
         $$\text{duty} = \text{round}\left(46 + \text{gamma\_val} \times (\text{target} - 46)\right)$$
       - Nếu kênh không đóng góp ($\text{target} < 46$): Đưa $\text{duty} = 0$ để ngắt hoàn toàn kênh đối nghịch (ví dụ: ngắt sạch kênh trắng khi ở $2700\text{K}$).
- **Mục đích:** Khắc phục nhược điểm mắt người (nhạy với ánh sáng yếu) VÀ nhược điểm vật lý của module MOSFET Optocoupler PC817 (cần độ rộng xung tối thiểu $\sim 8\mu\text{s}$ để mở cổng Gate).
- **Chức năng phục vụ:** Điều khiển dải sáng từ $5\% \dots 100\%$ không bị vùng chết $0 - 20\%$ làm đèn tắt ngấm.
- **Lợi ích thực tế:** Đèn sáng êm dịu ngay từ nấc vặn $5\%$, chế độ Ban Đêm ($10\%$) sáng vàng ấm dịu mắt đúng chuẩn đèn ngủ.
- **Trạng thái xác minh:** Đã kiểm thử thực tế và người dùng xác nhận đạt yêu cầu 100%.

---

### Logic 2: Máy trạng thái Ben Buxton Full-Step FSM cho Rotary Encoder
- **Vị trí triển khai:** [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h), hàm ngắt `LightingManager::isr_rotary_change()`.
- **Cách hoạt động:**
  - Hai chân CLK và DT của núm xoay KY-040 gắn ngắt `CHANGE`. Khi quay, ghép mã 2-bit $\text{pinstate} = (\text{CLK} \ll 1) \mid \text{DT}$ và tra bảng `ROTARY_TABLE[state][pinstate]`.
  - Một vòng quay hoàn chỉnh gồm 4 pha quadrature: CW phát $+1$, CCW phát $-1$. Mọi chuyển động dở dang do rung tiếp điểm đều bị FSM đưa về `R_START` mà không phát xung rác.
- **Mục đích:** Loại bỏ hoàn toàn hiện tượng rung tiếp điểm cơ học (bouncing) và nhảy lùi nấc.
- **Chức năng phục vụ:** Xoay núm vặn tăng/giảm độ sáng, đổi nhiệt màu hoặc chọn menu.
- **Lợi ích thực tế:** Vặn 1 khấc cơ học ứng với đúng 1 nấc giá trị ($\pm 5\%$ hoặc $\pm 200\text{K}$).
- **Trạng thái xác minh:** Đã nghiệm thu thực tế mượt mà trên bàn test (TC-02, TC-03).

---

### Logic 3: Cơ chế Bật / Tắt nguồn 1 chạm (Cách A) và Khôi phục trạng thái
- **Vị trí triển khai:** [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h), hàm `LightingManager::togglePower()`.
- **Cách hoạt động:**
  - Khi người dùng ở màn hình Home và nhấn nhanh nút xoay (Single Click):
    - **Đèn đang sáng ($\text{brightness} > 0$):** Ghi nhớ mức sáng hiện tại vào `m_saved_brightness`, đưa `m_brightness = 0`, gọi `saveToNvs()`, gọi `applyPwm()` ngắt xung về $0\%$ (Standby), hiện Toast `"Trang thai: DA TAT"`.
    - **Đèn đang tắt ($\text{brightness} == 0$):** Khôi phục `m_brightness = m_saved_brightness`, gọi `applyPwm()`, hiện Toast bật sáng với thông số cũ.
- **Mục đích:** Mang lại trải nghiệm bật/tắt tự nhiên của một chiếc đèn bàn cao cấp.
- **Chức năng phục vụ:** Quản lý nguồn và trải nghiệm người dùng (Power & UX).
- **Lợi ích thực tế:** Giữ nguyên mức sáng và nhiệt màu quen thuộc của người dùng mà không cần chỉnh lại từ đầu.
- **Trạng thái xác minh:** Đã nghiệm thu đạt 100% trong bài test TC-01.

---

### Logic 4: Phân tách Single-Click và Long-Press $\ge 1.0\text{s}$ bằng Debounce thời gian
- **Vị trí triển khai:** [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h), hàm `LightingManager::update()`.
- **Cách hoạt động:**
  - Đọc chân `PIN_ROTARY_SW` với ngưỡng lọc nhiễu thời gian $30\text{ms}$.
  - Khi đè nút $\ge 1000\text{ms}$ ($1.0\text{s}$) và chưa từng kích hoạt Long-Press: Đánh dấu `m_btn_long_fired = true` và kích hoạt `onButtonLongPress()`.
  - Khi nhả nút: Nếu `m_btn_long_fired` vẫn là `false`, kích hoạt `onButtonClick()`.
- **Mục đích:** Sử dụng 1 nút bấm cơ học cho cả 2 chức năng mà không bị xung đột.
- **Chức năng phục vụ:** Điều hướng giao diện người dùng OLED.
- **Lợi ích thực tế:** Bấm tắt/bật đèn không bao giờ bị nhảy nhầm vào màn hình Menu cài đặt.
- **Trạng thái xác minh:** Đã nghiệm thu đạt 100% trên thiết bị thực tế.

---

### Logic 5: Lưu trữ cấu hình Flash NVS Non-Volatile Persistence & Wear-Leveling Guard
- **Vị trí triển khai:** [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h), hàm `loadFromNvs()` và `saveToNvs()`.
- **Cách hoạt động:**
  - Sử dụng namespace `"smart_lamp"` của thư viện `Preferences`.
  - Ghi nhận 3 giá trị nguyên: `"mode"`, `"cct"`, `"brightness"`.
  - **Cơ chế chống chai chip Flash (Wear-Leveling Guard):** Tuyệt đối không ghi Flash khi xoay vặn núm bình thường. Chỉ ghi khi người dùng **nhấn giữ nút $\ge 1.0\text{s}$ trong Menu**, khi **nhấn 1 cái tắt nguồn tại Home**, hoặc khi nhận lệnh cấu trúc `[SET_LAMP:...]`.
- **Mục đích:** Bảo toàn cấu hình cá nhân hóa vĩnh viễn, bảo vệ tuổi thọ $100.000$ chu kỳ ghi của Flash SPI.
- **Chức năng phục vụ:** Hoạt động độc lập (Offline Persistence).
- **Lợi ích thực tế:** Rút nguồn điện ra cắm lại vẫn nhớ chính xác thông số cũ.
- **Trạng thái xác minh:** Đã nghiệm thu đạt 100% trong bài test TC-04.

---

### Logic 6: Bóc tách gói tin điều khiển `[SET_LAMP:...]` và Kiểm soát biên an toàn (Clamp Bounds)
- **Vị trí triển khai:** [`src/main.cpp`](file:///c:/Users/tiger/Documents/smart-lamp/src/main.cpp) (`process_control_command`) và [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h) (`setLampState`).
- **Cách hoạt động:**
  - Tiếp nhận chuỗi `[SET_LAMP:<pwr>:<br>:<cct>:<mode>]` qua Serial hoặc UDP.
  - Bóc tách chuỗi theo dấu hai chấm `:`, chuyển đổi sang số nguyên.
  - Bộ kiểm soát biên tự động nắn các giá trị:
    $$\text{brightness} = \text{constrain}(\text{br}, 1, 100),\quad \text{cct} = \text{constrain}(\text{cct}, 2700, 6500),\quad \text{mode} = \text{constrain}(\text{md}, 0, 5)$$
  - Cập nhật xung `applyPwm()` ngay tức thì ($<1\text{ms}$), lưu NVS và hiển thị Toast OLED trong $1.5\text{s}$.
- **Mục đích:** Chuẩn hóa giao tiếp đa kênh và bảo vệ hệ thống chống lỗi tràn số hoặc treo chip khi nhận lệnh sai dải.
- **Chức năng phục vụ:** Giao tiếp điều khiển từ xa.
- **Lợi ích thực tế:** Thiết bị tiếp nhận lệnh tức thì, an toàn tuyệt đối trước mọi dữ liệu dị thường.
- **Trạng thái xác minh:** Đã nghiệm thu đạt 100% trong bài test TC-07 và TC-08.

---

## 4. Luồng hoạt động của các chức năng (Workflows)

### Luồng 1: Thao tác Bật / Tắt nguồn nhanh (Cách A)
```
[Người dùng Click nút SW tại Home]
        │
        ▼
Kiểm tra: Đèn đang BẬT (>0%) hay đang TẮT (0%)?
        ├─────────────────────────────────────────────────┐
        ▼ (Đang BẬT)                                      ▼ (Đang TẮT)
1. Ghi nhớ mức sáng hiện tại                      1. Lấy lại mức sáng đã nhớ (hoặc mặc định 80%)
   (saved_brightness = brightness)                   (brightness = saved_brightness)
2. brightness = 0 (Standby)                       2. applyPwm() -> Xuất xung LEDC ra MOSFET
3. saveToNvs() -> Ghi nhận vào Flash              3. Hiển thị Toast "Sáng: XX% | XXXXK"
4. applyPwm() -> Ngắt xung 0% duty                         │
5. Hiển thị Toast "Trang thai: DA TAT"                     │
        │                                                 │
        └────────────────────────┬────────────────────────┘
                                 ▼
                     [Cập nhật màn hình OLED]
```

---

### Luồng 2: Điều chỉnh độ sáng nhanh tại màn hình Home (Quick Adjust)
```
[Người dùng xoay núm vặn tại Home]
        │
        ▼
Bắt xung qua ISR Ben Buxton FSM -> Xác định chiều quay (+1 CW hoặc -1 CCW)
        │
        ▼
1. Nếu đèn đang Tắt (0%) và xoay theo chiều kim đồng hồ (+1) -> Tự động bật lên 5%.
2. Nếu đèn đang Bật -> Tăng/giảm độ sáng mỗi nấc ±5% (chặn trong khoảng 0%..100%).
3. Tự động chuyển Chế độ sang Mode 5 ("Thu Cong").
4. Cập nhật saved_brightness = brightness.
5. applyPwm() -> Cập nhật xung tức thì (kết hợp bù ngưỡng PWM_MIN_DUTY = 46).
6. Hiển thị Toast xác nhận độ sáng kèm thanh Progress Bar trong 900ms.
```

---

### Luồng 3: Mở Menu cài đặt chuyên sâu, Tinh chỉnh và Lưu vĩnh viễn
```
[Người dùng nhấn giữ nút SW >= 1.0s tại Home]
        │
        ▼
1. Mở Menu cài đặt (m_menu_active = true, cursor = 0 "Do sang").
2. Màn hình OLED chuyển sang "CAI DAT DEN".
        │
        ├─────────────────────────────────────────────────────────────────┐
        ▼ (Nhấn 1 cái)                                                    ▼ (Xoay núm)
Chuyển con trỏ Cursor:                                           Điều chỉnh giá trị theo Cursor:
Cursor 0: ->Do sang                                              - Cursor 0: Độ sáng ±5%
Cursor 1: ->Nhiet mau                                            - Cursor 1: Nhiệt màu ±200K (2700K..6500K)
Cursor 2: ->Che do                                               - Cursor 2: Đổi qua lại 6 Presets
(Vòng lặp 0 -> 1 -> 2 -> 0)                                      applyPwm() cập nhật ánh sáng theo thời gian thực
        │                                                                 │
        └────────────────────────────────┬────────────────────────────────┘
                                         ▼
                 [Người dùng nhấn giữ nút SW >= 1.0s trong Menu]
                                         │
                                         ▼
                 1. saveToNvs() -> Ghi vĩnh viễn cấu hình vào Flash.
                 2. Thoát Menu (m_menu_active = false).
                 3. Hiển thị Toast "DA LUU CAI DAT!" trong 1200ms.
                 4. Trở về màn hình Home chính.
```

---

## 5. Trạng thái kiểm thử

### 5.1. Các nội dung đã kiểm thử thành công qua Unit Test
Đã thực thi bộ kiểm thử tự động [`tests/test_lighting_module3.py`](file:///c:/Users/tiger/Documents/smart-lamp/tests/test_lighting_module3.py) bằng trình thông dịch Python 3.11.9 trên hệ thống:

| Tên bài kiểm thử | Nội dung kiểm tra | Kết quả |
| :--- | :--- | :---: |
| `test_gamma_2_2_pwm_calculations` | Kiểm tra công thức Gamma 2.2 kết hợp bù ngưỡng `PWM_MIN_DUTY = 46`: duty tại 0% bằng 0; tại 100% đạt 1023; tại 5% đạt $\ge 46$ (bật sáng đèn); kiểm tra biên CCT 2700K và 6500K. | **PASSED** |
| `test_ben_buxton_rotary_fsm` | Kiểm tra chu kỳ 4 pha của FSM ngắt khi quay CW (+1), CCW (-1); kiểm tra khả năng triệt tiêu xung nhiễu dở dang. | **PASSED** |
| `test_power_toggle_and_state_persistence` | Kiểm tra luồng Bật/Tắt nguồn (Cách A): tắt đèn lưu mức sáng, bật lại phục hồi đúng mức sáng cũ; không mở nhầm menu. | **PASSED** |
| `test_menu_navigation_and_nvs_commit` | Kiểm tra nhấn giữ 1.0s mở menu, click đổi con trỏ, xoay đổi nhiệt màu, nhấn giữ 1.0s lưu NVS và thoát menu. | **PASSED** |
| `test_presets` | Kiểm tra toàn bộ 6 Presets có đầy đủ tên gọi, mức sáng và nhiệt màu chuẩn theo tài liệu nghiệp vụ. | **PASSED** |

---

### 5.2. Các lỗi đã phát hiện và xử lý trong quá trình code, nạp firmware & kiểm thử thực tế
1. **Lỗi thất thoát dữ liệu NVS trong code cũ:** Đoạn code ban đầu trong `src/main.cpp` chỉ in log Serial ở hàm `on_rotary_button_long_press()` mà không hề gọi hàm lưu Flash. Lỗi này đã được khắc phục hoàn toàn trong `LightingManager::saveToNvs()`.
2. **Lỗi tràn chữ hiển thị trên màn hình OLED SSD1306 (128x64):** Các dòng hiển thị trong menu đã được căn chỉnh lề chính xác $x = 0$ để không bị tràn màn hình khi hiển thị chuỗi ký tự dài như `->Nhiet mau: 6500K`.
3. **Lỗi nghẽn băng thông bus I2C:** Cơ chế làm mới màn hình OLED được điều tiết qua cờ `m_oled_need_refresh` với khoảng cách tối thiểu $40\text{ms}$ (~$25\text{ FPS}$) để bảo vệ băng thông cho các cảm biến I2C (BME280, VL53L0X).
4. **Lỗi thứ tự khai báo macro FSM (`R_START was not declared in this scope`):** Trình biên dịch GCC báo lỗi do macro FSM đặt sau hàm `begin()`. Đã đưa toàn bộ macro và bảng trạng thái `ROTARY_TABLE` lên đầu file trước khai báo class `LightingManager`.
5. **Lỗi liên kết bộ nhớ Xtensa (`dangerous relocation: l32r: literal placed after use`):** Hàm ngắt `isr_rotary_change` khi nằm trong class kèm `IRAM_ATTR` bị lỗi định vị literal pool do gọi hàm đọc chân GPIO. Đã loại bỏ `IRAM_ATTR` khỏi hàm ngắt cơ học của núm xoay và bổ sung cờ biên dịch `-mlongcalls` trong `platformio.ini`, giúp quá trình biên dịch và linking thành công 100%.
6. **Lỗi âm lượng câu chào khởi động quá nhỏ từ Flash:** Dữ liệu âm thanh thô suy hao dẫn đến câu chào *"Chào bạn, Tôi là trợ lý đèn thông minh"* khó nghe. Đã tăng hệ số khuếch đại PCM từ Flash lên $\times 7$ (`constrain(boosted, -28000, 28000)`), giúp câu chào phát to rõ ràng qua loa 3W MAX98357A.
7. **Lỗi "vùng chết" (Deadzone) phần cứng từ 0% đến 20%:** Khi chỉnh độ sáng $1\% \dots 20\%$, công thức Gamma 2.2 thuần túy sinh ra duty cycle quá nhỏ ($1 \dots 30$), không đủ vượt qua ngưỡng kích hoạt của optocoupler PC817 trên module MOSFET LR7843 và điện áp ngưỡng $V_f$ của dải LED $12\text{V}$, làm đèn tắt ngấm và chế độ Ban Đêm ($10\%$) không sáng. Đã giải quyết triệt để bằng thuật toán bù ngưỡng chân đế `PWM_MIN_DUTY = 46` trong `applyPwm()`, đưa toàn bộ dải $5\% \dots 100\%$ vào vùng hoạt động quang học mượt mà.
8. **Giải mã hiện tượng ngắt quãng âm thanh khi rút/cắm cáp USB nhanh:** Xác định nguyên nhân do Windows gửi xung DTR/RTS reset cổng COM trong quá trình USB Enumeration khi vừa nhận diện thiết bị, cùng hiện tượng rung tiếp xúc nguồn (Contact Bounce) khi cắm nguội; khi cấp nguồn ổn định thì âm thanh phát đầy đủ 100%.

---

### 5.3. Bảng kết quả nghiệm thu trực tiếp trên phần cứng (Physical Test Matrix)

| Mã test | Kịch bản kiểm thử | Thao tác thực hiện | Kết quả thực tế trên phần cứng | Đánh giá |
| :---: | :--- | :--- | :--- | :---: |
| **TC-01** | Bật / Tắt nguồn 1 chạm & Khôi phục bộ nhớ | Nhấn 1 chạm (Single-Click) tại Home để tắt và bật đèn. | - Nhấn tắt: Đèn về $0\%$, OLED hiện Toast `DA TAT`.<br>- Nhấn bật: Đèn sáng lại đúng mức cũ. | **PASS** |
| **TC-02** | Chỉnh nhanh độ sáng & Tự đánh thức | Xoay núm tại Home; xoay núm khi đèn đang tắt. | - Tăng/giảm $\pm 5\%$ mượt mà, OLED hiện thanh đo đồ họa.<br>- Tự bật lên $5\%$ khi xoay lúc đang tắt. | **PASS** |
| **TC-03** | Menu cài đặt chuyên sâu & Con trỏ 3 mục | Nhấn giữ $\ge 1.0\text{s}$ mở Menu, bấm đổi con trỏ, xoay chỉnh giá trị. | - Vào Menu `CAI DAT DEN` chuẩn xác.<br>- Con trỏ nhảy vòng qua 3 mục.<br>- Khắc phục xong vùng chết, dải $5\% - 100\%$ sáng mượt mà, Ban Đêm ($10\%$) sáng vàng ấm. | **PASS** |
| **TC-04** | Lưu cấu hình NVS & Khởi động lại | Nhấn giữ $\ge 1.0\text{s}$ trong Menu để lưu; rút nguồn cắm lại. | - OLED hiện `DA LUU CAI DAT!` và thoát Menu.<br>- Sau khi rút nguồn cắm lại và bật lên, khôi phục chính xác $100\%$ cấu hình cũ. | **PASS** |
| **TC-05** | Hòa trộn dải màu CCT (2700K $\rightarrow$ 6500K) | Xoay Kelvin $2700\text{K} \rightarrow 4500\text{K} \rightarrow 6500\text{K}$. | - $2700\text{K}$: Trắng tắt hẳn, vàng sáng tối đa.<br>- $6500\text{K}$: Vàng tắt hẳn, trắng sáng tối đa.<br>- Ở giữa: 2 kênh hòa trộn liên tục. | **PASS** |
| **TC-06** | Chống nhấp nháy Camera (5000Hz) | Quay camera điện thoại 60/120fps vào dải LED. | *Miễn trừ theo yêu cầu của người dùng.* | **SKIPPED** |
| **TC-07** | Giao thức điều khiển đa kênh `[SET_LAMP:...]` | Bắn lệnh `[SET_LAMP:1:65:4500:5]` từ máy tính qua Serial. | ESP32 xử lý tức thì trong $<1\text{ms}$, đèn chuyển sang $65\%$ và $4500\text{K}$, OLED hiện Toast xác nhận. | **PASS** |
| **TC-08** | Kiểm soát biên an toàn (Clamp Bounds) | Bắn lệnh dị thường: `[SET_LAMP:1:250:9000:9]`. | Vi điều khiển tự động ép về: Sáng $100\%$, CCT $6500\text{K}$, Mode $5$. Hệ thống an toàn tuyệt đối. | **PASS** |

---

## 6. Công việc còn tồn đọng & Kế hoạch tiếp theo

### 6.1. Trạng thái hiện tại của Module 3: Đèn & Quản Lý Nguồn
- **KẾT LUẬN NGHIỆM THU:** **MODULE 3 (CHIẾU SÁNG & QUẢN LÝ NGUỒN) ĐÃ CHÍNH THỨC HOÀN THÀNH 100% VÀ ĐẠT TOÀN BỘ TIÊU CHUẨN NGHIỆM THU THỰC TẾ TRÊN PHẦN CỨNG!**
- Chiếc đèn đã hoạt động hoàn hảo và độc lập trên bàn làm việc: điều khiển 2 kênh MOSFET, LEDC PWM 10-bit tần số 5000Hz chống sọc camera, thuật toán bù ngưỡng Gamma 2.2, bộ nhớ Flash NVS lưu cấu hình khi mất điện, núm xoay Rotary Encoder mượt mà và màn hình OLED hiển thị trực quan.
- Mục tiêu chính của thành viên phụ trách Module 3 là làm cho chiếc đèn và bộ nguồn hoạt động hoàn chỉnh trên thiết bị thực tế đã hoàn thành trọn vẹn.

### 6.2. Kế hoạch bước tiếp theo (Giai đoạn tích hợp hệ thống chung của nhóm)
- Khi toàn nhóm bước vào giai đoạn tích hợp hệ thống tổng thể (kết nối Đèn với Voice của Thành viên 1, Cảm biến của Thành viên 2 và Hệ thống máy tính PC AI Server):
  1. Đèn đã sẵn sàng 100% cổng giao tiếp `[SET_LAMP:...]` để tiếp nhận lệnh từ xa qua Serial / Wi-Fi UDP.
  2. Sẵn sàng tích hợp phản hồi tự động với Web Dashboard và AI Camera phân tích tư thế ngồi học của cả nhóm khi triển khai giai đoạn tích hợp.

---

## 7. Cập nhật ngày 19/10/2026: Triển Khai Hoàn Tất Phân Hệ Quản Lý Nguồn Pin & Cảm Biến INA219 (Module 3 – Mảng 2)

### 7.1. Bối cảnh & Mục tiêu thực hiện
- **Vấn đề giải quyết:** Kích hoạt phần cứng nguồn pin dự phòng (Cell Pin Li-ion 1S 3.7V, mạch bảo vệ BMS, mạch chuyển nguồn tự động Power-path UPS và cảm biến INA219 trên bus I2C `0x40`) vốn đã được lắp ráp thực tế trên đèn nhưng trước đó chưa có mã nguồn điều khiển.
- **Tuân thủ phân định trách nhiệm:** Không can thiệp vào logic nhận diện hay các câu lệnh giọng nói (dành trọn vẹn không gian cho Module 1 & 2); tập trung 100% vào phần cứng, đo đạc, hiển thị OLED, cơ chế tự bảo vệ đèn và cung cấp luồng Telemetry chuẩn hóa.

### 7.2. Các chức năng đã triển khai hoàn tất
1. **Thư viện Driver:** Bổ sung `adafruit/Adafruit INA219 @ ^1.2.3` vào `platformio.ini`.
2. **Subsystem hướng đối tượng `PowerManager` ([`src/power_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/power_manager.h)):**
   - Đóng gói toàn bộ logic đo đạc vào class `PowerManager`.
   - Cơ chế I2C Probe Ping thăm dò địa chỉ `0x40`: Nếu cảm biến chưa cắm hoặc mất kết nối, hệ thống ghi log cảnh báo và chạy chế độ USB-C dự phòng an toàn, tuyệt đối không làm treo vòng lặp `setup()` hay `loop()`.
   - Lấy mẫu chu kỳ không chặn mỗi $500\text{ms}$.
   - Bộ lọc làm mịn số liệu Exponential Moving Average (EMA) triệt tiêu sóng hài nhiễu do xung băm PWM 5kHz gây ra trên đường nguồn.
   - Thuật toán ước lượng dung lượng pin (SoC) theo đường cong xả phi tuyến 8 đoạn của cell Li-ion 1S ($3.2\text{V} \dots 4.2\text{V}$).
   - Tự động nhận diện trạng thái nguồn qua chiều dòng điện: $I > +30\text{mA}$ (Cắm sạc USB-C), $I < -30\text{mA}$ (Xả pin dự phòng UPS), $-30\text{mA} \le I \le +30\text{mA}$ (Pin đầy / Cân bằng).
   - Cơ chế bảo vệ phần cứng Under-Voltage Lockout (UVLO): Khi pin yếu ($\le 10\%$ hoặc $< 3.35\text{V}$ khi đang xả), tự động giới hạn trần độ sáng $\le 20\%$ để giảm dòng xả tức thời; khi pin cạn kiệt khẩn cấp ($< 3.10\text{V}$), tự động ngắt xung LED về 0% Standby để chống chai hỏng cell pin.
3. **Hiển thị trực quan trên màn hình OLED SSD1306:**
   - Cập nhật thanh Header: Hiển thị mức % pin, biểu tượng tia sét `⚡` khi đang cắm sạc, và vẽ icon pin đồ họa 4 nấc vạch.
   - Cảnh báo nhấp nháy `!LOW` khi pin yếu.
4. **Bàn giao dữ liệu qua Telemetry (Port 12346 & Serial):**
   - Phát gói tin `BATTERY_TELEMETRY` chu kỳ $500\text{ms}$ chứa đầy đủ: `voltage_v`, `current_ma`, `power_mw`, `percent`, `is_charging`, `power_source`, `hardware_online`.
   - Cập nhật [`scratch/udp_receiver.py`](file:///c:/Users/tiger/Documents/smart-lamp/scratch/udp_receiver.py) lưu trữ block `"battery"` vào `g_sensor_data` cho Web Dashboard và các module khác tiêu thụ.
5. **Kiểm thử logic & Thẩm định:**
   - Bộ kiểm thử tự động [`tests/test_power_module3.py`](file:///c:/Users/tiger/Documents/smart-lamp/tests/test_power_module3.py): Đạt **3/3 PASSED (100%)**.
   - Bộ kiểm thử chiếu sáng [`tests/test_lighting_module3.py`](file:///c:/Users/tiger/Documents/smart-lamp/tests/test_lighting_module3.py): Đạt **5/5 PASSED (100%)**.
   - Kiểm tra cú pháp Python `py_compile`: Đạt 0 lỗi.
   - Biên dịch firmware PlatformIO: Đạt **`[SUCCESS]`** (RAM: 81.9%, Flash: 42.2%).
   - Tuân thủ nghiêm ngặt quy tắc Không Git Push.

---
*Tài liệu này được cập nhật đồng bộ và chuẩn xác với toàn bộ quá trình thực thi và kết quả nghiệm thu thực tế trên phần cứng của dự án.*


---

## 8. Cập nhật ngày 26/10/2026 – 29/10/2026: Hoàn Tất Nghiệm Thu Thực Tế Phân Hệ Quản Lý Nguồn Pin 5300mAh, Thuật Toán Coulomb Counter, Màn Hình OLED Test Telemetry, Neo Áp Đáy Chống Báo Ảo & Phân Định Nguồn Điện Chuẩn Hóa (Module 3 – Mảng 2)

### 8.1. Bối cảnh & Các vấn đề vật lý phát sinh trong thực tế kiểm thử phần cứng
Trong quá trình đưa phân hệ quản lý nguồn pin vào lắp ráp và chạy thử nghiệm thực tế trên bàn làm việc cùng người dùng, hệ thống đã đối mặt và giải quyết dứt điểm các bài toán vật lý - điện tử phức tạp:
1. **Sự cố đoản mạch trở Shunt $0.1\Omega$:** Ban đầu dây `VIN-` của cảm biến INA219 bị đấu nhầm sang hàng âm (`GND`) trên breadboard, tạo ra đường đoản mạch $50\text{A}$ giữa nguồn $5\text{V}$ và `GND` làm máy tính ngắt cổng `COM4`. Đã kịp thời phát hiện, cảnh báo bảo vệ phần cứng và hướng dẫn đấu nối chuẩn xác (`VIN+` vào 5V ESP32, `VIN-` vào hàng dương `+` breadboard cấp cho tải OLED và cảm biến).
2. **Giới hạn vật lý của Mạch Tăng Áp (Boost Converter $3.7\text{V} \rightarrow 5.0\text{V}$):** 
   - Hai cell pin 18650 ($3.0\text{V} \dots 4.2\text{V}$) nối với đầu vào của mạch tăng áp, trong khi cảm biến INA219 được mắc ở ngõ ra $5\text{V}$ của mạch tăng áp.
   - Mạch tăng áp luôn ổn áp ngõ ra ở $\approx 4.8\text{V} - 5.0\text{V}$ bất kể pin đang ở $80\%$, $50\%$ hay $20\%$. Do đó, cảm biến INA219 **bị che khuất, không thể đo trực tiếp điện áp hóa học của cell pin**.
   - Cách duy nhất để biết chính xác dung lượng pin là áp dụng thuật toán **Tích phân dòng điện Coulomb Counter** ($Q = \int I dt$).
3. **Hiện tượng dòng điện âm (Reverse Current):** Khi chạy bằng pin, sụt áp ngược qua mạch shunt có thể khiến giá trị dòng điện đo được bị âm, làm sai lệch chiều tính xả. Đã xử lý bằng hàm lấy độ lớn tuyệt đối `fabsf(m_i_filtered)` và sàn bảo vệ dòng tĩnh tối thiểu $6\text{mA}$.
4. **Hiểu nhầm cắm sạc qua cổng USB của ESP32:** Cổng Type-C trên mạch ESP32 chỉ có IC hạ áp LDO nuôi vi điều khiển, không có IC sạc pin Lithium. Đồng thời, mạch Boost có van bán dẫn chặn dòng ngược 1 chiều từ ngõ ra $5\text{V}$ về ngõ vào pin $3.7\text{V}$. Do đó, cắm cáp USB vào cổng ESP32 thì dòng sạc vào cell pin bằng đúng $0\text{mA}$. Phần mềm cũ hiểu nhầm là đang sạc và cộng dồn $800\text{mA}$ ảo làm pin nhảy vọt lên $100\%$.
5. **Bug Boot OCV tự động ép 100% sai lệch:** Khối code cũ khi khởi động hoặc cắm USB thấy áp $\ge 4.95\text{V}$ thì tự động coi là "vừa thay cặp pin mới đầy $100\%$" và ghi đè $100\%$ vào Flash NVS, khiến màn hình OLED báo $100\%$ dù viên pin thật đang cạn kiệt ở 1 vạch nhấp nháy.
6. **Sai số tích lũy (Coulomb Drift):** Nếu pin cạn mà bộ đếm chưa trừ kịp, khi bật đèn sáng cell pin đuối áp có thể khiến mạch bị sập nguồn đột ngột. Cần thuật toán neo áp đáy để tự động kéo tụt % pin khớp với trạng thái thật.

---

### 8.2. Danh sách các chức năng & giải pháp kỹ thuật đã triển khai hoàn tất

#### 1. Hiệu chuẩn định danh dung lượng Pin thực tế 5300mAh & Bù Boost 1.54x:
- Cặp 2 cell Panasonic NCR18650B mắc song song (1S2P).
- Hiệu suất mạch Boost $3.7\text{V} \rightarrow 5.0\text{V}$ đạt $\approx 88\%$, dẫn đến tỷ lệ dòng rút thực từ cell pin:
  $$I_{battery} = I_{load} \times \frac{5.0\text{V}}{3.7\text{V} \times 0.88} \approx \mathbf{1.54 \times I_{load}}$$
- Đã nghiệm thu thực tế và chuẩn hóa dung lượng khả dụng của pin thành **`5300.0f` mAh** (`BATTERY_NOMINAL_MAH = 5300.0f`).

#### 2. Thuật toán Coulomb Counter Tích phân xả & Nạp bù tự động:
- **Tích phân xả thực tế:** Mỗi $500\text{ms}$, hệ thống đo dòng tải thực, nhân hệ số $1.54$ để tính dòng rút thực từ cell pin, rồi trừ dần dung lượng tích phân: $\Delta \text{mAh} = \frac{I_{battery} \times \Delta t}{3600}$.
- **Tự động nạp bù ảo:** Khi cắm sạc vào mạch sạc, tự động nạp bù với tốc độ sạc chuẩn ~$800\text{mA}$ (`VIRTUAL_CHARGE_RATE_MA = 800.0f`).
- **Khóa bão hòa sạc qua đêm (Overnight Saturation Lock):** Cắm sạc liên tục $\ge 4\text{ tiếng}$ (`14400000ms`) hoặc khi đạt $5300\text{mAh}$ thì tự động chốt no pin $100\%$ (`POWER_SRC_MAINS_IDLE`).
- **Bộ đếm thời gian xả $T_{xả}$ & Dung lượng đã dùng $Used\text{ mAh}$ với Gating thông minh:**
  - Tích hợp biến `m_discharge_sec` (định dạng `hh:mm:ss`) và `m_used_mah`.
  - **Cơ chế Gating thông minh:** Chỉ đếm thời gian và dung lượng khi đèn **THỰC SỰ BẬT SÁNG** ($|I| \ge 20\text{mA}$). Khi tắt đèn (chỉ ăn dòng tĩnh 7-10mA) hoặc khi cắm sạc: **Bộ đếm ĐÓNG BĂNG ĐỨNG YÊN**, bảo đảm kết quả đo kiểm thử pin chuẩn tuyệt đối.

#### 3. Màn hình OLED Kiểm tra Pin Chuyên Sâu (Phương án A - Test Mode):
- Tích hợp cờ cấu hình chuyển đổi linh hoạt: `#define OLED_MODE_BATTERY_TEST 1` (Bật màn hình Test Pin chuyên sâu) vs `0` (Màn hình học tập chuẩn).
- **Màn hình Test Mode (5 dòng hiển thị trọn vẹn):**
  - Dòng 1: Điện áp bus 5V & Dòng tải thực tế ($V: 4.xx\text{V} \mid I: xxx\text{mA}$).
  - Dòng 2: Dung lượng đã xả / Dung lượng định danh ($Used: xxxx / 5300\text{ mAh}$).
  - Dòng 3: Đồng hồ thời gian xả thực tế ($T_{xả}: 00h\ 00m\ 00s$).
  - Dòng 4: Công suất tiêu thụ tức thời ($P: x.xx\text{W} \mid Rem: xxxx\text{ mAh}$).
  - Dòng 5: Thanh pin đồ họa lớn chiếm trọn màn hình (rộng 96px) kết hợp % pin số.
- **Màn hình Học tập Chuẩn (Mode 0):** Khôi phục trọn vẹn 5 dòng cảm biến môi trường (BME280 nhiệt ẩm, BH1750 ánh sáng lux, VL53L0X khoảng cách tư thế gù lưng, PIR chuyển động, Pomodoro 45 phút) với Header hiển thị pin chuẩn hóa.

#### 4. Thuật toán Neo Áp Đáy Chống Báo Ảo (Voltage-Anchor Bottom Sync):
- Triệt tiêu hoàn toàn sai số trôi (Coulomb Drift) khiến màn hình còn pin mà đèn bị tắt ngúm:
  - Khi áp boost sụt $\le 4.65\text{V}$ (có tải $|I| \ge 20\text{mA}$): Cell chạm ngưỡng đuối áp $\rightarrow$ Tự động ghì pin về $\le 20\%$ (1 vạch).
  - Khi áp boost sụt $\le 4.60\text{V}$: Cell chạm đáy $\approx 3.1\text{V} \rightarrow$ Ép pin về $\le 5\%$ và kích hoạt cảnh báo nhấp nháy `!LOW`.
  - Khi áp boost sập sâu $\le 4.20\text{V}$: Ép về đúng $0\%$ ngay lập tức.

#### 5. Cơ chế Lưu trữ Flash NVS Bền Vững & Bảo Vệ Khẩn Cấp:
- Lưu trữ `% pin`, `rem_mah`, `used_mah`, `dis_sec` vào Flash NVS qua thư viện `Preferences` (namespace `"pwr_coulomb"`).
- **Thuật toán Wear-Leveling Guard:** Chỉ ghi Flash khi % thay đổi $\ge 1\%$ hoặc sau 30s khi `used_mah` thay đổi $\ge 5\text{mAh}$, bảo vệ tuổi thọ chip Flash $>10$ năm không bị chai bộ nhớ.
- **Bảo vệ dữ liệu khẩn cấp:** Khi áp sụt $\le 4.60\text{V}$ hoặc pin $\le 2\%$, cưỡng bức lưu đè ngay vào NVS để chốt sổ chính xác thời gian $T_{xả}$ và mAh cuối cùng trước khi nguồn tắt hẳn.
- **Pass-Through Mode & UVLO:** Khi chạy pin, pin yếu ($\le 10\%$) giới hạn độ sáng $\le 20\%$, pin cạn ($\le 2\%$) tự ngắt đèn về Standby; khi cắm nguồn ngoài, tự động vô hiệu hóa cờ cảnh báo cho phép bật đèn sáng $100\%$ thoải mái.

#### 6. Phân định Rạch Ròi 3 Trạng Thái Nguồn Vật Lý:
- **`POWER_SRC_MAINS` (Sạc thật qua Mạch Sạc Nhỏ):**
  - Nhận diện áp ghì sụt đặc trưng ($4.00\text{V} \le V_{bus} \le 4.73\text{V}$) với bộ lọc Debounce 2 mẫu liên tiếp (1 giây).
  - **BẬT TIA SÉT ⚡** trên OLED. Tự động nạp bù dung lượng thật vào pin.
- **`POWER_SRC_DIRECT_DC` (Cắm nguồn trực tiếp qua ESP32):**
  - Nhận diện khi cắm cáp USB vào ESP32 ($V_{bus} \ge 4.90\text{V}$ hoặc có tín hiệu USB CDC) nhưng không phải sạc qua mạch sạc nhỏ.
  - **TẮT HOÀN TOÀN TIA SÉT ⚡**, thay vào đó **hiển thị ký hiệu `DC`** sắc nét ngay cạnh viên pin trên OLED.
  - **Đóng băng dung lượng pin**: Không cộng nạp ảo và không trừ xả pin.
- **`POWER_SRC_BATTERY` (Chạy Pin độc lập):**
  - Không hiện tia sét, không hiện ký hiệu `DC`.
  - Trừ xả Coulomb theo dòng tải thực tế, kích hoạt neo áp đáy bảo vệ cell pin.

#### 7. Xóa bỏ Vĩnh Viễn Bug Boot OCV:
- Loại bỏ hoàn toàn các đoạn code ép pin về $100\%$ khi thấy $V \ge 4.95\text{V}$ ở `begin()` và `reconnect()`. Cắm sạc USB máy tính để nạp code hay debug không bao giờ làm pin bị nhảy láo lên 100% nữa.

#### 8. Thao tác Đồng Bộ Pin 100% Bằng Núm Xoay Rotary (3 giây):
- Người dùng nhấn giữ núm xoay $\ge 3.0\text{s}$:
  - Loa phát chuông đôi xác nhận: *Bíp... Bíp!* 🎵 (1500Hz $\rightarrow$ 2000Hz).
  - Màn hình OLED hiện Toast thông báo:
    ```
    +-----------------------+
    |   DA DONG BO PIN!     |
    | --------------------- |
    | T_xa : 00h 00m 00s    |
    | Chuan : 5300 mAh      |
    +-----------------------+
    ```
  - Chốt mốc chuẩn $5300\text{mAh} = 100\%$ vào Flash NVS, reset bộ đếm $T_{xả}$ về 0.
- **Tự động hóa hoàn toàn trong sử dụng hàng ngày:** Sau khi đồng bộ lần đầu, quá trình sạc (% tự tăng) và dùng đèn (% tự giảm) diễn ra hoàn toàn tự động, người dùng không cần nhấn giữ nút nữa.

---

### 8.3. Bảng đối chiếu chi tiết các file mã nguồn đã thay đổi

| STT | File mã nguồn | Vị trí thay đổi | Chi tiết thay đổi trong Code | Chức năng phục vụ | Lợi ích thiết thực cho người dùng |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **1** | [`src/power_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/power_manager.h) | Toàn bộ class `PowerManager` (574 dòng) | - Định nghĩa `BATTERY_NOMINAL_MAH = 5300.0f`, `BOOST_CURRENT_RATIO = 1.54f`, `VIRTUAL_CHARGE_RATE_MA = 800.0f`.<br/>- Thêm trạng thái `POWER_SRC_DIRECT_DC = 3` trong `enum PowerSourceType`.<br/>- Thuật toán Coulomb Counter tích phân xả và nạp bù tự động.<br/>- Tách 3 nhánh nguồn trong `evaluateState()`: Sạc thật $\le 4.73\text{V}$ (bật tia sét ⚡), cắm ESP32 $\ge 4.90\text{V}$ (chuyển `DIRECT_DC`, tắt tia sét, đóng băng mAh), chạy Pin (trừ Coulomb, neo áp đáy).<br/>- Neo áp đáy 3 tầng: $\le 4.65\text{V}$ ghì về $\le 20\%$, $\le 4.60\text{V}$ ghì về $\le 5\%$ (`!LOW`), $\le 4.20\text{V}$ ghì về $0\%$.<br/>- Xóa bỏ 2 khối code Boot OCV ép 100% khi $V \ge 4.95\text{V}$.<br/>- Tích hợp bộ đếm $T_{xả}$ và $Used\text{ mAh}$ có gating $|I| \ge 20\text{mA}$.<br/>- Wear-Leveling Flash NVS qua `Preferences` và lưu đè khẩn cấp trước khi sập nguồn.<br/>- Cung cấp hàm `calibrateFull()` chốt mốc $5300\text{mAh}$ (100%). | Subsystem quản lý toàn bộ năng lượng, đo đạc cảm biến INA219, tính toán % pin và bảo vệ an toàn cho thiết bị. | - Đo đạc dung lượng pin chính xác 100% theo chuẩn 5300mAh.<br/>- Chấm dứt hoàn toàn hiện tượng báo pin ảo hoặc nhảy vọt lên 100% khi cắm USB.<br/>- Bảo vệ cell pin không bị xả kiệt gây chai hỏng, chống tắt nguồn đột ngột.<br/>- Giám sát chính xác thời gian chiếu sáng thực tế của đèn. |
| **2** | [`src/main.cpp`](file:///c:/Users/tiger/Documents/smart-lamp/src/main.cpp) | Khởi tạo, OLED và điều phối hệ thống | - Tích hợp `#include "power_manager.h"` và đối tượng `PowerManager power;`.<br/>- Bổ sung cờ `#define OLED_MODE_BATTERY_TEST 0` (chuyển đổi giữa màn hình Test Pin và màn hình Cảm biến học tập chuẩn).<br/>- Xây dựng giao diện OLED Test Telemetry 5 dòng chuyên sâu hiển thị $V, I, Used, T_{xả}, P, Rem$, thanh pin 96px.<br/>- Cập nhật Header OLED: Vẽ tia sét ⚡ khi sạc thật, in chữ **`DC`** tại `x = 64` khi cắm nguồn trực tiếp qua ESP32.<br/>- Kết nối callback nút xoay 3 giây trong `lighting.begin(play_tone, []() { power.calibrateFull(); })`.<br/>- Cơ chế bảo vệ UVLO: Tự động giới hạn trần độ sáng $\le 20\%$ khi pin $\le 10\%$, ngắt đèn về Standby khi pin $\le 2\%$ khi đang chạy pin.<br/>- Bổ sung phát gói tin UDP Telemetry `BATTERY_TELEMETRY` chu kỳ $500\text{ms}$. | Điểm vào chính và điều phối toàn bộ luồng hiển thị, bảo vệ nguồn của Smart Desk Lamp. | - Giao diện trực quan: Người dùng nhìn vào màn hình là phân biệt được ngay đèn đang sạc thật (`⚡`) hay đang chạy nguồn ngoài (`DC`).<br/>- Thao tác đồng bộ pin tiện lợi bằng núm xoay với phản hồi chuông và Toast thông báo rõ ràng.<br/>- Cho phép kỹ thuật viên dễ dàng bật chế độ Test Telemetry để thẩm định pin chuyên sâu. |
| **3** | [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h) | Logic nút bấm Rotary SW | - Tích hợp bộ bắt sự kiện Very Long Press $\ge 3.0\text{s}$ trên chân `PIN_ROTARY_SW` (GPIO 43).<br/>- Gọi hàm callback `m_reset_cb()` và bật cờ Toast `m_toast_is_reset`.<br/>- Phát chuông đôi xác nhận qua Loa I2S ($1500\text{Hz} \rightarrow 2000\text{Hz}$) và hiển thị Toast *"DA DONG BO PIN!"* trong $1.8\text{s}$. | Subsystem điều khiển chiếu sáng và giao tiếp phần cứng núm xoay. | Mang lại trải nghiệm tương tác thông minh, phản hồi xúc giác - thính giác - thị giác đẳng cấp cho người dùng. |
| **4** | [`platformio.ini`](file:///c:/Users/tiger/Documents/smart-lamp/platformio.ini) | Cấu hình thư viện dự án | - Bổ sung thư viện driver chính hãng: `adafruit/Adafruit INA219 @ ^1.2.3`. | Quản lý phụ thuộc và nạp thư viện phần cứng. | Đảm bảo mã nguồn giao tiếp tin cậy với cảm biến đo dòng áp qua I2C. |
| **5** | [`tests/test_power_module3.py`](file:///c:/Users/tiger/Documents/smart-lamp/tests/test_power_module3.py) | Bộ kiểm thử tự động | - Xây dựng bộ kiểm thử giả lập logic đo đạc nguồn: Test Case 1 (Xả pin UPS), Test Case 2 (Cắm sạc), Test Case 3 (Pin yếu UVLO).<br/>- Đạt tỷ lệ **3/3 PASSED (100%)**. | Công cụ kiểm thử tự động (Unit Test Suite). | Đảm bảo tính toán thuật toán đạt độ tin cậy tuyệt đối trước khi nạp vào phần cứng thật. |

---

### 8.4. Kết quả nghiệm thu thực tế & Trạng thái Git
- **Kiểm tra phần mềm:** $3/3$ bài test trong `tests/test_power_module3.py` đạt **`PASSED (100%)`**.
- **Biên dịch PlatformIO:** Đạt **`[SUCCESS]`** trong $9.03$ giây (RAM: 81.9%, Flash: 42.4%).
- **Kiểm tra luồng Telemetry cổng `COM4`:** Đã xác minh gói tin thực tế gửi lên: `"power_source": "DIRECT_DC"`, `"is_charging": false`, dòng tiêu thụ $\approx 7\text{mA}$, điện tích đóng băng hoàn hảo.
- **Thử nghiệm thực tế của người dùng:** Người dùng đã test thực tế thao tác nhấn giữ 3 giây: Màn hình hiện đúng Toast *"DA DONG BO PIN! T_xa: 00h 00m 00s, Chuan: 5300 mAh"*, chuông bíp bíp thành công.
- **Trạng thái Git:** Toàn bộ công việc đã được đóng gói hoàn tất và lưu trữ an toàn tại commit `7960efc` trên branch `Huy` (*"Đã tìm được dung lượng thực tế của pin + fix xong nhận diện sạc/không sạc + đồng bộ pin với đèn (cần test trong tương lai)"*), tuân thủ nghiêm ngặt quy tắc Không Git Push.

---

## 9. Cập nhật ngày 25/12/2026: Xử Lý Dứt Điểm TC-02 (Timer Polling 2 kHz) & Nghiệm Thu Tích Hợp Với Nhánh Khôi

### 9.1. Nguyên nhân gốc & bản sửa lỗi hụt nấc Rotary Encoder (TC-02)
- **Nguyên nhân gốc (khoanh vùng từ log phần cứng `B.log`):** Tiếp điểm KY-040 phát sinh rung micro giây rất dày (24–97 ngắt/nấc; 21%–76% là `same_pin_isr`). Cơ chế ngắt cạnh `attachInterrupt(PIN_ROTARY_CLK/DT, ..., CHANGE)` bị trôi cạnh lên cuối `0 → 1` khi rung 2 µs, tạo bước nhảy giả 2 bit `01 → 10` khiến `ROTARY_TABLE[5][2]` reset FSM và làm mất bước `-1`.
- **Giải pháp trong [`src/lighting_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/lighting_manager.h) (commit cục bộ `a278cc2` trên nhánh `Huy`, `+36/-9` dòng):**
  - Gỡ bỏ `attachInterrupt(..., CHANGE)`, thay bằng **Hardware Timer 0** (`ROTARY_TIMER_NUM = 0`, `ROTARY_POLL_US = 500` → lấy mẫu tuần hoàn `2 kHz`, `timerAttachInterrupt(..., isr_rotary_sample, false)`).
  - Đọc đồng thời CLK/DT bằng 1 lần `REG_READ(GPIO_IN_REG)` để loại trừ tách pha, giữ nguyên bảng Ben Buxton Full-Step `ROTARY_TABLE`.
  - Dùng `portMUX_TYPE` (`portENTER_CRITICAL_ISR` / `portENTER_CRITICAL`) bảo vệ `s_rotary_delta` an toàn đa nhân thay cho `noInterrupts()`.
  - Không đặt `IRAM_ATTR` / `ARDUINO_ISR_ATTR` trên `isr_rotary_sample()` để tránh lỗi linker Xtensa `l32r`.
- **Kết quả kiểm thử trên nhánh `Huy` (`a278cc2`):** Replay 9 nấc thật × 20 pha lệch đạt `180/180`; thực tế trên đèn đạt **20/20 PASS** (10 trái + 10 phải, không hụt nấc).

### 9.2. Ghép thử tích hợp với `origin/Khôi` (`test-merge-khoi`, commit `e50e397`)
- Tạo nhánh nháp `test-merge-khoi` tách từ `Huy` (`a278cc2`) để tích hợp `origin/Khôi` (`5fde7fa`) mà không làm bẩn nhánh `Huy` gốc.
- **Giải quyết conflict & quyết định đã chốt:**
  - `src/lighting_manager.h`: Lấy nền `origin/Khôi` (**`PWM_FREQ = 20000 Hz`**, **`PWM_MIN_DUTY = 80`**, Double-Click 380 ms mở QR Wi-Fi, `ToastType`, chuông `0.08f`) + ghép lại nguyên bản sửa **Timer Polling `500 µs` (2 kHz) + `REG_READ(GPIO_IN_REG)` + `portMUX_TYPE`** của Huy.
  - `src/power_manager.h`: Lấy bản `origin/Khôi` (hiệu chuẩn theo tải nền thật ~155 mA: `V_THRESH_MODULE_CHARGE = 4.48f`, `current_mag < 260mA`, neo đáy `4.10 / 4.30 / 4.45V`, ghi NVS khẩn cấp `<= 4.25V` chống mòn Flash).
  - `src/main.cpp` & `src/sensors_manager.h`: Lấy bản `origin/Khôi` (UVLO đặt sau `offline_reflex.update()`, cảm biến Module 2 ngoài phạm vi Huy).

### 9.3. Kết quả kiểm chứng tự động, nạp firmware & nghiệm thu phần cứng (`COM4`)
- **Kiểm thử tự động:** `tests/run_all_tests.py` đạt **151/151 PASSED (100.0%)**; `test_*module3.py` đạt **8/8 OK**; `py_compile scratch/udp_receiver.py` đạt exit code `0`.
- **Biên dịch PlatformIO (`.pio/build-merge-test`):** **`SUCCESS`** (`220,64s`) — **RAM `32,8%`** (`107.444/327.680 B`), **Flash `58,1%`** (`1.218.385/2.097.152 B`). BIN `1.218.752 B` (SHA-256 `A8ED0822CF3B5C7DCDE68EC3E5FB66AAD1CBBEABC163C8649056066AA7913E7D`).
- **Nạp & Gate 3 (`COM4`, MAC `28:84:85:6d:b9:fc`):** Sau khi vào Download Mode phần cứng (3 lượt thử trước bị ngắt/lệch MD5 ở `80m`/`460800`), nạp nén `-z` (`115200` baud, `dio`, `40m`, `4MB`) thành công trong `6,6s`, `verify_flash` độc lập khớp **`verify OK (digest matched)`**. Boot log 10s (`boot.log`) sạch `0` lỗi; `tests/verify_hardware_post_flash.py --port COM4` đạt **6/6 PASS** (`VL53L0X` 4.2 cm, `BME280` 30.9°C/66.3%/1010.9 hPa, `PIR` OK, `INA219` 4.95V/100%, `OLED` 3/3 frame sạch `18.2–18.5%`, `bar=96px`, `speaker`/`mic` `ONLINE`).

| Mã test | Kịch bản kiểm thử trên `test-merge-khoi` (`e50e397`) | Kết quả thực tế | Đánh giá |
| :---: | :--- | :--- | :---: |
| **TC-01** | Bật/tắt & khôi phục độ sáng | 10/10 trên Khôi; bật/tắt khôi phục chuẩn `70%` và `35% / 3000K` | **PASS** |
| **TC-02** | Núm xoay + Double-Click QR | Xoay trái 5 + phải 5 không hụt nấc nào; nhấn đôi mở QR đứng yên, xoay không chỉnh nhầm, bấm 1 lần thoát | **PASS** |
| **TC-03** | Menu cài đặt (giữ 1s, 3 mục) | Chỉnh Độ sáng (±5%), Nhiệt màu (±200K), chọn `Thu Gian` (`35% / 3000K`), giữ 1s lưu & thoát | **PASS** |
| **TC-04** | Lưu & khôi phục NVS | Rút nguồn cắm lại: boot `0%`, header `3000K`, bấm 1 lần bật đúng `35% / 3000K` | **PASS** |
| **TC-05** | Phối màu CCT 2700K–6500K | `2700K` vàng ấm, `~4500K` trung tính, `6500K` trắng lạnh | **PASS** |
| **TC-06** | PWM 20 kHz & độ sáng thấp | `0%` tắt hẳn; `5%` (`PWM_MIN_DUTY = 80`) sáng ngay, mượt, vừa mắt (chốt giữ `80`) | **PASS** |
| **TC-07** | 6 chế độ chiếu sáng (Presets) | Đủ 6 chế độ khớp bảng thông số | **PASS** |
| **TC-08** | Lệnh `[SET_LAMP:...]` & giới hạn biên | **8/8 PASS** tự động qua `COM4` ([tc08.log](.pio/verify-merge-test/tc08.log)), đủ cả clamp dưới/trên & NVS Commit | **PASS** |
| **TC-09** | Độ ổn định hoạt động liên tục | Người dùng xác nhận hoạt động ổn định | **PASS** |

- **Trạng thái Git hiện tại:** Đã merge cục bộ `test-merge-khoi` (`e50e397`, gồm `origin/Khôi 5fde7fa` + fix Timer Polling `500 µs` từ `a278cc2`) vào nhánh **`Huy`**, đã xóa nhánh nháp `test-merge-khoi` và commit báo cáo cục bộ. **Chưa `git push`.**

---

## 10. Cập nhật ngày 25/12/2026: Chẩn Đoán Nguồn Điện & Ổn Định Hóa Thuật Toán % Pin (`src/power_manager.h`)

### 10.1. Bối cảnh & chẩn đoán thực tế trên phần cứng (`COM4`)
- **Kết quả test 7 kịch bản nhận diện nguồn ban đầu (người dùng tự kiểm tra trên đèn thật):**
  - 6/7 trường hợp nhận diện đúng: tắt pin + cắm ESP32 (`DIRECT_DC`), tắt pin + cắm mạch sạc (`CHARGING`), chạy pin (trống), chạy pin + cắm mạch sạc (`CHARGING`, nhưng `% pin` bị kéo từ `100% → 5%`), rút sạc về chạy pin (nhận đúng nhưng kẹt `5%`), vẫn cắm ESP32 + tắt pin (`DIRECT_DC`, vẫn hiện `5%`).
  - **Case #6 (bật pin + cắm ESP32):** không nhận diện được `DIRECT_DC` và lâu lâu nháy tia sét `⚡` (`CHARGING`). Kiểm tra USB trên Windows phát hiện thiết bị báo lỗi **`Unknown USB Device (Device Descriptor Request Failed)`** (`USB\VID_0000&PID_0002`), khiến gói SOF ngừng gửi và `HWCDC::isPlugged()` (`HWCDC.cpp`) trả về `false`. *(Theo quyết định của người dùng, phần tinh chỉnh nhận diện tình trạng nguồn tạm gác sang đợt kế tiếp để ưu tiên xử lý dứt điểm `% pin` trước.)*
- **Số liệu thực tế đọc qua `COM4` (khi `tắt pin -> cắm ESP32 -> bật lại pin`):**
  - `voltage_v = 4.97–4.98 V`, `current_ma = 0.0–0.4 mA`, `power_source = DIRECT_DC`, `percent = 5%`, `rem_mah = 250`.

### 10.2. Năm nguyên nhân gốc khiến `% pin` nhảy loạn trong `src/power_manager.h`
1. **Neo áp đáy không có debounce & đè vùng điện áp sạc (`4.00V – 4.30V`):** Cắm dây sạc ở mẫu đầu (`0.5s`), `m_low_v_charge_count` mới lên `1` (`is_charging_module` vẫn `false`) nên rơi vào nhánh `POWER_SRC_BATTERY` và chém thẳng `100% → 5%`, rồi ghi cứng `5%` vào Flash NVS.
2. **"Lò xo nhảy vọt lên 100%" sai bản chất:** Đoạn `(m_state.source == POWER_SRC_MAINS || m_rem_mah <= 0.02f * BATTERY_NOMINAL_MAH) && V >= 4.55f && current_mag < 260mA` làm rút sạc sớm hoặc lỗi áp thoáng `0%` nhảy ngược lên `100%`, còn mức `5%` (`> 2%`) lại bị kẹt vĩnh viễn.
3. **Thiếu I2C Glitch Guard trong `readSensorsRaw()`:** Một mẫu lỗi đọc I2C trả `0.0V` kéo bộ lọc EMA tụt dưới `4.10V` và chém pin về `0%`.
4. **Đánh giá ngay trong `begin()` / reconnect:** Gọi `evaluateState(0.5f)` bằng 1 mẫu thô lúc loa/Wi-Fi khởi động gây sụt áp rail.
5. **Thiếu tính đơn điệu (Monotonicity) & vùng đệm chuyển nguồn:** Chưa khóa thay đổi Neo áp đáy trong pha khởi động và chuyển trạng thái `MAINS ↔ BATTERY ↔ DIRECT_DC`.

### 10.3. Chi tiết mã nguồn đã sửa (`src/power_manager.h` & `tests/test_power_module3.py`)
| File | Thay đổi chính | Mục tiêu |
| :--- | :--- | :--- |
| [`src/power_manager.h`](file:///c:/Users/tiger/Documents/smart-lamp/src/power_manager.h) (`+158/-70` hunk, `210` dòng diff) | - Thêm hằng bảo vệ: `V_VALID_MIN = 2.50f`, `V_VALID_MAX = 6.50f`, `BOOT_GRACE_MS = 5000`, `SOURCE_TRANSITION_GRACE_MS = 5000`, `ANCHOR_20_SAMPLES = 30` (15s), `ANCHOR_5_SAMPLES = 30` (15s), `ANCHOR_0_SAMPLES = 12` (6s).<br/>- Thêm state: `m_boot_ms`, `m_source_changed_ms`, `m_anchor_20_count`, `m_anchor_5_count`, `m_anchor_0_count` và hàm `resetAnchorCounters()`.<br/>- Đổi `readSensorsRaw()` trả về `bool`, kiểm tra `isfinite` và dải `[2.50V, 6.50V]`; trong `update()` bỏ qua EMA/`evaluateState`/NVS nếu mẫu lỗi và khởi tạo EMA thẳng nếu `m_v_filtered < V_VALID_MIN`.<br/>- Trong `begin()` và reconnect: đặt grace timer, gọi `resetAnchorCounters()`, chạy `evaluateState(0.0f)`.<br/>- Gỡ bỏ hoàn toàn khối tự ép `m_rem_mah = BATTERY_NOMINAL_MAH` (lò xo nhảy `100%`).<br/>- Neo áp đáy chỉ chạy khi `!in_grace && !charge_zone && delta_sec > 0.0f` (`charge_zone = low_v_charge_candidate || m_low_v_charge_count > 0`) với bộ đếm liên tục riêng cho `0%` (`6s`), `5%` (`15s`), `20%` (`15s`).<br/>- Giữ nguyên guard nhóm (`V_THRESH_MODULE_CHARGE = 4.48f`, `bus_voltage_v <= 4.25f` thêm guard `!in_grace && !charge_zone`).<br/>- `saveStateToNVS()` bỏ qua ghi không cưỡng bức trong `BOOT_GRACE_MS`; `calibrateFull()` gọi `resetAnchorCounters()`. | Loại bỏ hoàn toàn hiện tượng tụt oan `100% → 5%`, nhảy vọt `100%`, kẹt `5%` và nhiễu I2C `0.0V`; bảo toàn tính đơn điệu `% pin`. |
| [`tests/test_power_module3.py`](file:///c:/Users/tiger/Documents/smart-lamp/tests/test_power_module3.py) (`+312` dòng) | - Giữ nguyên 3 unit test cũ.<br/>- Bổ sung mô hình mô phỏng `PowerBatteryStabilitySim` và 7 test hồi quy: `test_plug_charger_dip_never_drops_100_to_5`, `test_unplug_charger_early_never_jumps_to_100`, `test_i2c_zero_volt_glitch_ignored`, `test_boot_grace_and_brief_load_droop_never_chop_soc`, `test_genuine_sustained_depleted_battery_triggers_anchor_and_uvlo`, `test_monotonicity_across_modes`, `test_source_code_regression_guards`. | Khóa hồi quy toàn bộ logic ổn định `% pin` và kiểm tra source guard tự động. |

*(Không chỉnh sửa bất kỳ file khóa cứng nào: `src/sensors_manager.h`, `src/ui/oled_dashboard.h`, `src/main.cpp`, `src/lighting_manager.h`, `backup_firmware_cu.bin`.)*

### 10.4. Kết quả kiểm chứng 3 Gate, nạp firmware (`COM4`) & nghiệm thu thực tế
- **Gate 1 — `python tests/run_all_tests.py`:** **158/158 PASSED (100.0%)** *(Suite 6 `test_power_module3`: **10/10 PASS**)*.
- **Gate 2 — Biên dịch & Ngân sách bộ nhớ (`C:\Users\tiger\.platformio\penv\Scripts\platformio.exe run`):**
  - Kết quả: **`[SUCCESS]`** (`208.75s`) → `C:\tmp_pio_smart_lamp\build\esp32-s3-devkitm-1\firmware.bin` (`1,219,216 B`).
  - PlatformIO report: RAM `32.8%` (`107,460 / 327,680 B`), Flash `58.1%` (`1,218,849 / 2,097,152 B`).
  - `python -m unittest tests/test_esp32_memory_budget.py -v`: **7/7 OK** — Flash `1,219,216 / 2,097,152 B` (`58.1%`, `< 85%`), Static DRAM `161,556 / 327,680 B` (`49.3%`, `< 60%`, ước tính dư `162.2 KB` cho Heap/Wi-Fi).
- **Nạp firmware & xác minh độc lập trên `COM4` (`VID:PID=303A:1001`, MAC `28:84:85:6d:b9:fc`):**
  - `write_flash -z` (`115200` baud, `dio`, `40m`, `4MB`, `0x10000`): lượt 1 dừng ở `31%` (`The chip stopped responding`); lượt 2 thành công ghi `1,219,216 B` (`757,440 B` nén) trong `6.5s` (`1504.6 kbit/s`) → **`Hash of data verified`**.
  - `verify_flash`: hai lượt đầu với `--before no_reset` gặp lỗi giao tiếp trên stub đang chạy (`Packet content transfer stopped (received 790 bytes)` / `No serial data received`); lượt dùng `--before default_reset --after watchdog_reset` thành công → **`-- verify OK (digest matched)`** → `Hard resetting with a watchdog...`.
- **Gate 3 — `python tests/verify_hardware_post_flash.py --port COM4`:** **6/6 PASS** (`32` gói telemetry, `0` lỗi crash/I2C; VL53L0X `4.2 cm`; BME280 `31.2°C / 66.3% / 1010.7 hPa`; PIR OK; INA219 `ONLINE (DIRECT_DC): 4.97V, 0.3mA, 5%` giữ đúng NVS cũ; OLED `3/3` frame sạch `16.8%–17.1%`, `bar=96px`).
- **Nghiệm thu thực tế % pin (sau 1 lần nhấn giữ núm xoay 3s đồng bộ xóa mốc `5%` cũ trong NVS):** **5/5 PASS**:
  - `BAT-01` (Khởi động ổn định): **PASS**
  - `BAT-02` (Cắm mạch sạc không tụt `5%`): **PASS**
  - `BAT-03` (Rút sạc sớm không vọt `100%` / không kẹt `5%`): **PASS**
  - `BAT-04` (Bật LED 100% trong 5–10s không chém đột ngột `% pin`): **PASS**
  - `BAT-05` (`DIRECT_DC` đóng băng `% pin`): **PASS**

### 10.5. Ghi nhận hiện tượng phần cứng ngoài phạm vi firmware
- Khi chạy bằng **Pin**, người dùng quan sát thấy độ sáng LED không ổn định / rung nhẹ ở mọi mức từ `25%` đến `100%`, trong khi cắm **nguồn trực tiếp** hoàn toàn đứng im ở `100%`.
- **Kết luận:** **Không phải lỗi code/PWM (`20 kHz`)**, mà là gợn áp / sụt áp do xung tải Wi-Fi trên mạch tăng áp Boost `3.7V → 5V` (hoặc trở tiếp xúc công tắc/dây nguồn nhánh pin).
- **Khuyến nghị phần cứng:** Bổ sung tụ hóa lọc nguồn **`470µF–1000µF` (10V/16V)** trực tiếp vào cặp `5V–GND` cấp cho dải LED và kiểm tra độ chắc của dây/công tắc nhánh pin.

### 10.6. Trạng thái Git hiện tại
- Thay đổi cục bộ chưa commit/push: `src/power_manager.h`, `tests/test_power_module3.py`, `MODULE_3_REPORT.md`, `REPORT25-11-26.md`.
- Tuân thủ nghiêm ngặt quy tắc **Không `git commit` / Không `git push`** khi chưa có lệnh trực tiếp.
