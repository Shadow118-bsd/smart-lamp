# WORKSPACE AGENTS GUIDELINES & LOCK RULES

## 🔒 IMMUTABLE RULE: NO GIT PUSH WITHOUT EXPLICIT PERMISSION
> **CRITICAL INSTRUCTION FOR ALL AI ASSISTANTS / DEVELOPERS:**
> **DO NOT** run `git push` to any remote branch/repository under ANY circumstances unless the user explicitly and directly commands to push code (e.g. "push code", "đẩy code", "push lên").
> All code edits, builds, tests, or local commits may be done locally, but the remote repository MUST NOT be touched until explicitly instructed.

## 🔒 IMMUTABLE HARDWARE LOCK: SENSOR TELEMETRY SUBSYSTEM (MODULE 2)

> **CRITICAL INSTRUCTION FOR ALL AI ASSISTANTS / DEVELOPERS:**
> The following sensor hardware, pins, timings, calibration parameters, and filtering logic have been fully integrated, bench-tested, and locked.
> **DO NOT ALTER, REFACTOR, OR OVERWRITE THESE CONFIGURATIONS UNDER ANY CIRCUMSTANCES UNLESS THE USER EXPLICITLY REQUESTS TO CHANGE SENSORS.**

---

### 1. Verified Hardware Pin Assignments (DO NOT CHANGE)
| Subsystem | Component | Pins | Protocol / Notes |
| :--- | :--- | :--- | :--- |
| **I2C Bus** | BME280 + VL53L0X + OLED SSD1306 | **SDA = GPIO 8**, **SCL = GPIO 9** | Shared I2C Bus, **100kHz Clock Speed**, 100ms Timeout |
| **PIR Motion** | HC-SR501 / Mini PIR | **OUT = GPIO 7** | Digital Input |
| **Audio I2S** | MAX98357A 3W Mono Amp | **BCLK = GPIO 10**, **LRC = GPIO 11**, **DIN = GPIO 12** | **GAIN tied to GND (12dB)**, 16kHz 16-bit Mono |
| **OLED Display** | 0.96" SSD1306 (128x64) | **SDA = GPIO 8**, **SCL = GPIO 9** | I2C Addr `0x3C` (or `0x3D`) |

---

### 2. Time-of-Flight (VL53L0X) Calibrated Configuration & Anti-Spiking Rules
* **I2C Address:** `0x29`
* **Profile:** **Standard Desk Profile** (Balanced for $3.5\text{cm} \rightarrow 120\text{cm}$).
  * `tof.setMeasurementTimingBudget(50000);` (50ms budget)
  * `tof.startContinuous(50);`
  * **DO NOT** enable Long-Range mode (`setSignalRateLimit(0.1)` or `VcselPeriodPreRange = 18`), as this saturates close-range targets ($< 20\text{cm}$) and produces false error `8190`.
* **Anti-Spiking Hysteresis Filter:**
  * When `dist_mm < 35` or `0`: Hand touching / very close $\rightarrow$ clamp to `1.0cm` (`[CUI SAT!]`).
  * When `dist_mm >= 8190` (Phase error / Target out of range > 1.2m / Hand abruptly withdrawn / Angle dropout):
    * If error persists $< 6$ frames ($< 300\text{ms}$): **HOLD previous distance** to bridge transient gestures or quick head turns. **DO NOT clamp to 1.0cm!**
    * If error persists $\ge 6$ frames ($> 300\text{ms}$): Target withdrawn / empty desk $\rightarrow$ smoothly ramp to `120.0cm` (`[ROI BAN]`).
  * When `dist_mm` is valid ($35\text{mm} \dots 1200\text{mm}$):
    * `g_distance_cm = (0.60f * raw_cm) + (0.40f * g_distance_cm);`

---

### 3. Environmental Sensor (BME280) Configuration
* **I2C Address:** Auto-detect `0x76` or `0x77`.
* **Sampling:** Temp x1, Hum x1, Pressure x1, Filter x2, Normal mode.
* **Polling Rate:** Every 1000ms.

---

### 4. Motion & Presence (PIR) Configuration
* **Polling Rate:** Every 60ms.
* **Session Logic:** Continuous motion refreshes `g_last_motion_ms`. Absence of motion for $> 20$ seconds resets presence. Study timer tracks cumulative active session up to 45 minutes with progress bar on OLED.

---

### 5. Encapsulation & Code Integrity
* All sensor operations are encapsulated in `src/sensors_manager.h` and `main/smart_lamp_module2_sensors/sensors_manager.h`.
* When implementing future features (e.g., Rotary Encoder, Voice recognition commands, LED PWM dimming/CCT, Web UI themes):
  * **Access sensors exclusively through `sensors_manager` public getters** (`sensors.getDistanceCm()`, `sensors.getTemperature()`, etc.).
  * **NEVER modify or delete `sensors_manager.h`**.

---

## 🔒 IMMUTABLE HARDWARE & FIRMWARE LOCK: OLED SSD1306 DISPLAY SUBSYSTEM (MODULE 2)

> **CRITICAL INSTRUCTION FOR ALL AI ASSISTANTS / DEVELOPERS:**
> The OLED SSD1306 display configuration, hardware commands, refresh cadences, line anchoring, layout bounds, and task yielding parameters have been fully stabilized, bench-tested, and locked.
> **DO NOT ALTER, REFACTOR, OR OVERWRITE THESE CONFIGURATIONS UNDER ANY CIRCUMSTANCES UNLESS THE USER EXPLICITLY REQUESTS TO CHANGE THE OLED DISPLAY.**

---

### 1. Locked Display Files & Encapsulation
* The OLED display logic is strictly encapsulated in `src/ui/oled_dashboard.h`.
* **NEVER modify or delete `src/ui/oled_dashboard.h`**.
* All interactions (knob rotations, settings adjustments, toast status) must be rendered **INLINE** at Header (Line 0) and info lines.
* **DO NOT re-enable `draw_save_toast()`** or full-screen popup overlays in `update_oled_display()`, as full-screen boxes create an intrusive "white curtain" appearance.

---

### 2. Mandatory Anti-Jitter & Hardware Anchoring Invariants
* **Hardware Line Anchor:** `display.ssd1306_command(SSD1306_SETSTARTLINE | 0x00);` (Command `0x40`) MUST be issued before every render in both `update_oled_display()` and `draw_menu_screen()`. This prevents internal SSD1306 line register drift from jittering the screen.
* **Text Wrap Disabled:** `display.setTextWrap(false);` MUST be kept active. String overflows must never wrap to lower rows or displace neighboring lines.
* **I2C Clock Speed:** MUST remain locked at **100kHz** (`100000`). NEVER increase to 400kHz, as 400kHz corrupts shared bus communications with the VL53L0X ToF sensor and drops GDDRAM data bytes.
* **Wire Re-initialization Guard:** `display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR, false, false)` MUST pass `reset=false, periphBegin=false` to prevent resetting the shared I2C bus while other sensors are communicating.

---

### 3. Screen Refresh Cadence & FreeRTOS Scheduling Guard
* **Refresh Rates:**
  * Active interaction (knob rotating / menu navigation): **100ms** (~10 FPS).
  * Idle state: **200ms** (5 FPS smooth cadence).
* **Core Execution & Audio Yielding:**
  * `update_oled_display()` runs on **Core 1** within `loop()`.
  * `mic_stream_task` runs on **Core 1** with **Priority 1** (equal priority to `loop()`, matching the core where the I2S driver is installed).
  * `mic_stream_task` MUST execute `vTaskDelay(pdMS_TO_TICKS(4))` after every DMA audio processing block to yield CPU to `loop()` and `display.display()`. **NEVER remove this delay!** Removing it causes 100% CPU starvation, dropped I2C packets, and watchdog timeouts.

---

### 4. Page 7 Progress Bar Geometry Guard
* The study timer progress bar is strictly confined to **Page 7** ($y = 56 \dots 63$).
* Frame bounding box: `(x=0, y=56, width=96, height=7)`.
* Inner progress fill: `(x=1, y=57, width=progress_w, height=5)`.
* Counter text: `(x=100, y=56)`.
* **DO NOT change these coordinates.** Moving or resizing the progress bar will cause vertical row jumping or overflow off the screen.

---

### 5. Automated Verification
* Run `python tests/run_all_tests.py` or `python -m unittest tests/test_oled_display.py` before making any commits. All 17 OLED regression tests and lock integrity assertions must pass 100%.
