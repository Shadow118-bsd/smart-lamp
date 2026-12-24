# Kế Hoạch Thực Thi — Khắc Phục Lỗi Hụt Nấc Rotary Encoder (Module 3, Nhánh Huy)

**Mục tiêu:** Loại bỏ triệt để hiện tượng hụt nấc trên Rotary Encoder KY-040 (TC-02) thuộc Module 3 trên nhánh `Huy` bằng cách thay ngắt cạnh GPIO (`attachInterrupt(..., CHANGE)`) bằng lấy mẫu định kỳ `500 µs` (`2 kHz`) trên Hardware Timer của ESP32-S3, giữ nguyên máy trạng thái Ben Buxton Full-Step FSM và phép đọc đồng thời `REG_READ(GPIO_IN_REG)`.

**Nền tảng & phạm vi:**
- Nhánh Git: `Huy` (nền commit `dfc7022` + bản sửa A đã đọc đồng thời `GPIO_IN_REG`).
- Tệp mã nguồn duy nhất thay đổi: `src/lighting_manager.h`.
- Ngoại vi & phần cứng: ESP32-S3 (160 MHz CPU / 80 MHz APB), KY-040 trên `GPIO 2 (CLK)`, `GPIO 3 (DT)`, `GPIO 43 (SW)`.
- **Ngoài phạm vi đợt này:** Không merge nhánh Khôi, không đụng `sensors_manager.h` (Module 2), không đổi PWM (`5 kHz`, `PWM_MIN_DUTY = 46`), không `git commit` và không `git push`.

---

## 1. Căn Cứ Kỹ Thuật Từ Bằng Chứng Đo Thực Tế (`B.log`)

1. **Nguyên nhân gốc đã khoanh vùng tại Nấc 9 (FAIL, `lost = 0`, 97 mẫu ISR):**
   - Tiếp điểm KY-040 phát sinh rung dày ở cấp micro giây (`24–97` lần vào ISR/nấc; `21%–76%` là `same_pin_isr`).
   - Nấc 9 đã đi tới trạng thái `5` (`R_CCW_FINAL`, `pinstate = 01`). Sau `+2,97 ms`, tại cạnh mở `CLK: 0 → 1` kèm rung `2 µs` (`EDGE #71–#72`), ngắt cạnh `CHANGE` bỏ lỡ cạnh lên cuối cùng.
   - Suốt `63,37 ms` kế tiếp, chân vật lý đứng yên ở `11` nhưng firmware không được đánh thức. Khi núm vào khấc và `DT` chớp xuống `0`, ISR đọc ra `10` (`EDGE #73`), tạo nhảy giả 2 bit `01 → 10` khiến `ROTARY_TABLE[5][2]` reset về `0` và mất bước `-1`.
2. **Kiểm chứng mô phỏng trước triển khai trên chính 9 nấc của `B.log`:**
   - Bộ lấy mẫu định kỳ `500 µs` (`2 kHz`) + `ROTARY_TABLE` đạt **9/9 nấc trên 20/20 lệch pha lấy mẫu (180/180 = 100%)**.
   - Các pha hợp lệ trong thực tế kéo dài `≥ 2,0 ms` (`4–17+` mẫu/pha ở `500 µs`), còn rung gây mất cạnh nằm ở `2–120 µs`.

---

## 2. Thiết Kế Thay Đổi Trong `src/lighting_manager.h`

### 2.1. Hằng số và thành viên tĩnh
- Bổ sung hằng số cấu hình trong `LightingManager`:
  - `static const uint8_t  ROTARY_TIMER_NUM = 0;` (Hardware Timer 0 — đã kiểm tra chưa được dùng trên cả nhánh Huy và Khôi).
  - `static const uint64_t ROTARY_POLL_US   = 500;` (chu kỳ lấy mẫu `500 µs` = `2 kHz`).
- Bổ sung biến tĩnh (đúng quy ước `s_` trong `RULE.md` §4.1):
  - `static hw_timer_t* s_rotary_timer;`
  - `static portMUX_TYPE s_rotary_mux;` (khởi tạo `portMUX_INITIALIZER_UNLOCKED`).

### 2.2. Khởi tạo trong `begin()`
- Giữ nguyên `pinMode(PIN_ROTARY_CLK/DT/SW, INPUT_PULLUP)`, `s_rotary_fsm_state = R_START`, `s_rotary_delta = 0`.
- **Gỡ bỏ** 2 dòng `attachInterrupt(digitalPinToInterrupt(PIN_ROTARY_CLK/DT), ..., CHANGE)`.
- Khởi tạo Hardware Timer 0 với bộ chia động theo APB (`uint16_t divider = getApbFrequency() / 1000000UL;`, tương đương `80` ở `80 MHz` APB → `1 µs/tick`):
  - Nếu `s_rotary_timer != nullptr`, gọi `timerEnd(s_rotary_timer)` trước khi tạo lại.
  - `s_rotary_timer = timerBegin(ROTARY_TIMER_NUM, divider, true);`
  - `timerAttachInterrupt(s_rotary_timer, isr_rotary_sample, false);` (level-triggered, `intr_alloc_flags = 0` để tự tạm dừng an toàn khi `saveToNvs()` ghi Flash).
  - `timerAlarmWrite(s_rotary_timer, ROTARY_POLL_US, true);`
  - `timerAlarmEnable(s_rotary_timer);`

### 2.3. Hàm lấy mẫu `isr_rotary_sample()` (đặt trong `IRAM_ATTR`)
- Đọc thanh ghi `GPIO_IN_REG` **đúng 1 lần** (`const uint32_t gpio_state = REG_READ(GPIO_IN_REG);`).
- Tách `clk = (gpio_state >> PIN_ROTARY_CLK) & 1U`, `dt = (gpio_state >> PIN_ROTARY_DT) & 1U`, `pinstate = (clk << 1) | dt`.
- Tra bảng `ROTARY_TABLE[s_rotary_fsm_state & 0x0F][pinstate]` (`DRAM_ATTR`) bằng 1 biến cục bộ `next`, ghi lại `s_rotary_fsm_state = next`.
- Chỉ khi `result == DIR_CW` hoặc `result == DIR_CCW` mới vào `portENTER_CRITICAL_ISR(&s_rotary_mux)` để cộng/trừ `s_rotary_delta`.

### 2.4. Bàn giao `delta` trong `update()`
- Thay `noInterrupts()` / `interrupts()` bằng `portENTER_CRITICAL(&s_rotary_mux)` / `portEXIT_CRITICAL(&s_rotary_mux)` khi đọc và xóa `s_rotary_delta`, đảm bảo an toàn nguyên tử đa nhân trên ESP32-S3 mà không khóa ngắt toàn cục.
- Giữ nguyên toàn bộ `onRotaryTurn()`, `onButtonClick()`, `onButtonLongPress()`, `onButtonVeryLongPress()`, `applyPwm()`, `loadFromNvs()`, `saveToNvs()`, 6 presets và giao thức `[SET_LAMP:...]`.

---

## 3. Ràng Buộc An Toàn & Khóa Cứng

- [ ] **Bảo toàn Module 2:** Không chỉnh sửa `src/sensors_manager.h`, `main/smart_lamp_module2_sensors/sensors_manager.h`, I2C (GPIO 8/9), PIR (GPIO 7), I2S (GPIO 4/5/6/10/11/12).
- [ ] **Bảo toàn hợp đồng Module 3:** Giữ nguyên GPIO `2/3/43`, bảng `ROTARY_TABLE` 7×4, bước `±5%` và `±200K`, PWM `5 kHz / 10-bit / PWM_MIN_DUTY = 46`, nút bấm `SW` và logic NVS.
- [ ] **An toàn Flash & Watchdog:** Không gọi `Serial`, không cấp phát động, không ghi NVS trong `isr_rotary_sample()`; ISR nằm ở `.iram1`, cờ ngắt timer = `0` để không crash khi ghi Flash NVS.
- [ ] **An toàn Git:** Không `git commit`, không `git push`, không merge nhánh Khôi. Bản BIN A trước đó vẫn giữ nguyên tại `.pio/tc02-aba/A/firmware.bin` để rollback tức thì nếu cần.

---

## 4. Trình Tự Thực Thi & Tiêu Chí Nghiệm Thu (Checklist)

### Giai đoạn 1 — Cài đặt mã nguồn
- [ ] **Bước 1.1:** Chỉnh sửa duy nhất `src/lighting_manager.h` theo Mục 2.
- [ ] **Bước 1.2:** Rà `git diff dfc7022 -- src/lighting_manager.h` và `git diff --check`, xác nhận không còn `attachInterrupt` trên CLK/DT và không có lỗi khoảng trắng/cú pháp.

### Giai đoạn 2 — Kiểm chứng phần mềm tự động (cục bộ trên PC)
- [ ] **Bước 2.1 (Kiểm tra C++ trực tiếp trên mã ISR trích xuất):**
  - Xác nhận đúng 1 lần `REG_READ(GPIO_IN_REG)`, 0 lần `digitalRead()` cho CLK/DT.
  - Kiểm tra đủ 56 tổ hợp chuyển trạng thái (`7 trạng thái × 4 tổ hợp CLK/DT × 2 mặt nạ bit ngoài`).
  - Kiểm tra chuỗi CW, CCW, đảo chiều, rung nửa chu kỳ và hồi phục về `R_START`.
- [ ] **Bước 2.2 (Replay dữ liệu thực tế `B.log`):**
  - Chạy lại toàn bộ 9 cửa sổ từ `.pio/tc02-aba/B.log` (bao gồm ca lỗi Nấc 9) qua mô hình lấy mẫu `500 µs` trên 20 pha lệch.
  - **Tiêu chí PASS:** 9/9 cửa sổ cho đúng `delta = -1` ở 100% pha lệch, không có bước thừa hoặc sai chiều.
- [ ] **Bước 2.3 (Unit Test & Cú pháp dự án theo `RULE.md` §8):**
  - Chạy `python -B -m unittest discover -s tests -p "test_*module3.py" -v` → **Tiêu chí PASS:** `8/8 OK`.
  - Chạy `python -m py_compile scratch/udp_receiver.py` → **Tiêu chí PASS:** exit code `0`.

### Giai đoạn 3 — Build Firmware & Soi Mã Máy ELF
- [ ] **Bước 3.1:** Build PlatformIO vào thư mục build riêng (`.pio/build-huy-timer/`) với lệnh `python -m platformio run -e esp32-s3-devkitm-1`.
  - **Tiêu chí PASS:** `SUCCESS`, không có cảnh báo mới liên quan đến `lighting_manager.h`, ghi nhận RAM/Flash và SHA-256 của `firmware.bin`.
- [ ] **Bước 3.2 (Kiểm tra ELF bằng `nm` / `objdump`):**
  - Xác nhận `isr_rotary_sample` nằm trong phân vùng **`.iram1`** (không nằm ở `.flash.text` như trước).
  - Xác nhận trong thân `isr_rotary_sample` chỉ nạp địa chỉ `GPIO_IN_REG` (`0x6000403c`) đúng **1 lần**, tách bit 2 và bit 3 từ cùng thanh ghi.
  - Xác nhận `ROTARY_TABLE` nằm trong `.dram0`.

### Giai đoạn 4 — Bàn giao kết quả & Quyết định nạp đèn (tùy chọn của người dùng)
- [ ] **Bước 4.1:** Cập nhật tóm tắt thay đổi và bằng chứng kiểm chứng phần mềm vào `REPORT25-11-26.md` (hoặc báo cáo trực tiếp).
- [ ] **Bước 4.2:** Dừng trước bước nạp vào COM4 để người dùng quyết định có muốn nạp bản firmware mới lên đèn hay không (vì người dùng đã yêu cầu không tự ý test thêm).
