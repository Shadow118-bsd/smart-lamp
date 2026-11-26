# GEMINI SYSTEM INSTRUCTIONS - HARDWARE & GIT LOCK

Include and adhere to the guidelines specified in [AGENTS.md](file:///d:/H%E1%BB%8Dc/TuongTacNguoiMay/Project/smart-lamp/AGENTS.md).
1. Under NO circumstances should the sensor subsystem (BME280, VL53L0X, PIR, MAX98357A I2S, and SSD1306 OLED) or the OLED display subsystem (oled_dashboard.h, 0x40 hardware line anchor, 100kHz I2C clock rate, Page 7 progress bar geometry, or mic_stream_task 4ms yielding) be modified without explicit instruction from the user.
2. **STRICT GIT PUSH LOCK:** DO NOT run `git push` to any remote repository under ANY circumstances unless the user explicitly requests/commands to push code (e.g. "push code", "đẩy code", "push lên git"). All changes must remain local until explicit permission is given.
3. **MANDATORY 3-GATE VERIFICATION AFTER EVERY CODE CHANGE:**
   - **Pin/Circuit/Interference Check:** Run `python tests/run_all_tests.py` to verify zero GPIO/I2C/I2S/PWM/UDP conflicts and zero cross-module interference (especially Wi-Fi/Speaker/Sensors -> OLED).
   - **ESP32-S3 SuperMini Memory Check:** Always compile (`python -m platformio run`) and verify Static DRAM `< 60%` (of 320KB, no PSRAM) and Flash `< 85%` (of 2MB `app0` in 4MB Flash).
   - **Post-Flash Live Hardware Check:** After every flash (`python upload.py`), run `python tests/verify_hardware_post_flash.py` to confirm all physical sensors (VL53L0X, BME280, PIR, INA219) and OLED SSD1306 are reading cleanly with zero crashes/I2C errors (Speaker & Mic are tested manually by the user).
