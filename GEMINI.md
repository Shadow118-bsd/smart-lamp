# GEMINI SYSTEM INSTRUCTIONS - HARDWARE & GIT LOCK

Include and adhere to the guidelines specified in [AGENTS.md](file:///d:/H%E1%BB%8Dc/TuongTacNguoiMay/Project/smart-lamp/AGENTS.md).
1. Under NO circumstances should the sensor subsystem (BME280, VL53L0X, PIR, MAX98357A I2S, and SSD1306 OLED) or the OLED display subsystem (oled_dashboard.h, 0x40 hardware line anchor, 100kHz I2C clock rate, Page 7 progress bar geometry, or mic_stream_task 4ms yielding) be modified without explicit instruction from the user.
2. **STRICT GIT PUSH LOCK:** DO NOT run `git push` to any remote repository under ANY circumstances unless the user explicitly requests/commands to push code (e.g. "push code", "đẩy code", "push lên git"). All changes must remain local until explicit permission is given.
