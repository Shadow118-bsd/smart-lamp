# TC-02 Implementation Plan — Đọc CLK và DT cùng lúc trên nhánh Huy

> **For agentic workers:** Dùng `superpowers:executing-plans` trong phiên hiện tại, theo phạm vi và quyền của dự án.

**Mục tiêu** — Mỗi lần ngắt lấy một mẫu GPIO duy nhất để tránh ghép CLK và DT từ hai thời điểm khác nhau.

**Thiết kế** — Trong `LightingManager::isr_rotary_change()`, đọc `REG_READ(GPIO_IN_REG)` vào một biến `const uint32_t`. Từ mẫu đó lấy CLK ở GPIO 2 làm bit 1 và DT ở GPIO 3 làm bit 0 của `pinstate`.

**Nền tảng** — Huy `dfc7022`, PlatformIO, Arduino ESP32-S3, C++.

**Căn cứ** — [Phân tích nghiệp vụ §4.7](../../../PhanTIchNghiepVu.md), [RULE.md §7–8](../../../RULE.md), [AGENTS.md](../../../AGENTS.md) và yêu cầu TC-02.

## Ràng buộc

Giữ Full-Step Ben Buxton, bảng 7 × 4, ngắt CHANGE, GPIO 2/3/43, bước 5 điểm phần trăm và 200 K, PWM 5 kHz 10 bit với ngưỡng 46. Phạm vi thực hiện là mã nguồn Huy và kiểm tra phần mềm cục bộ. Việc nạp đèn, nghiệm thu trên COM4 và tích hợp Khôi nằm ngoài đợt này.

## Các điểm cần kiểm tra

Xét đủ bốn trạng thái CLK/DT, thứ tự hai bit khi đảo chiều, ảnh hưởng của các GPIO khác, số lần đọc thực tế trong mã máy và tính toàn vẹn của FSM.

## Thực hiện và xác minh

Tệp mã nguồn duy nhất cần sửa là `src/lighting_manager.h`. Đầu vào là thanh ghi GPIO 0–31, đầu ra là chỉ số cột 0–3 cho bảng FSM hiện có.

- [ ] Đối chiếu ISR gốc với yêu cầu một lần đọc. Xác nhận hai lệnh gọi `digitalRead` hiện tại và vị trí tra bảng.
- [ ] Thêm header `soc/gpio_reg.h`, thay riêng phép lấy `pinstate` bằng một lần đọc và tách hai bit qua các hằng chân hiện có.
- [ ] Kiểm tra trực tiếp biểu thức C++ của ISR với mẫu GPIO giả lập. Các cặp CLK/DT `00, 01, 10, 11` phải cho `0, 1, 2, 3` cả khi các bit khác đều bật. Mỗi ngắt đọc đúng một lần. Chu kỳ phải, trái, đảo chiều và chu kỳ dở phải cho kết quả giống FSM gốc.
- [ ] Chạy `python -m unittest discover -s tests -p "test_*module3.py"` và `python -m py_compile scratch/udp_receiver.py`. Yêu cầu 8 bài đạt và Python biên dịch thành công.
- [ ] Chạy `python -m platformio run -e esp32-s3-devkitm-1` với thư mục build riêng. Yêu cầu SUCCESS. Dùng `xtensa-esp32s3-elf-objdump -d -C` trên ELF để kiểm tra ISR chỉ nạp thanh ghi đầu vào một lần.
- [ ] Đối chiếu `git diff dfc7022`, `git diff --check` và `git status --short --branch`. Phân biệt kết quả kiểm chứng phần mềm với bằng chứng hụt nấc trên phần cứng.
