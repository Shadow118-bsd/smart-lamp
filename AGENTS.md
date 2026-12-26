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

### 2. Mandatory Anti-Jitter, Atomic Flush & Power Threshold Invariants
* **Atomic Page-Anchored Flush (`atomic_display_flush()`):**
  * **NEVER use `Adafruit_SSD1306::display()`** for frame updates. `Adafruit_SSD1306::display()` splits the 3-byte `0x21` (`COLUMNADDR`) command across 3 separate I2C `STOP` transactions (`0x21 [STOP] 0x00 [STOP] 0x7F [STOP]`), where `0x7F` gets misparsed as `SETSTARTLINE | 63` (vertical pixel/row jump), and calls `Wire.setClock()` twice per frame.
  * MUST flush via `atomic_display_flush()` in **Page Addressing Mode (`0x20 0x02`)**, independently anchoring every single 8px row (`Page 0..7`, `0xB0 | page`) and half-row (`col 0` and `col 64`) in atomic I2C transactions with zero `0x7F` bytes.
* **Atomic Hardware Shield (`enforce_hardware_shield()`):**
  * MUST send `0xA4` (`DISPLAYALLON_RESUME`), `0xA6` (`NORMALDISPLAY`), `0x2E` (`DEACTIVATE_SCROLL`), `0x20 0x02` (`Page Mode`), `0x40` (`SSD1306_SETSTARTLINE | 0x00`), `0xA1`, `0xC8`, `0xD3 0x00` (`SETDISPLAYOFFSET=0`), `0xDA 0x12` (`Alternative COM 128x64`), `0xA8 0x3F` (`64 MUX`), `0xAF` (`DISPLAYON`) in **ONE single atomic I2C transaction** before and after every frame.
  * **NEVER split double-byte commands (`0xD3 0x00`, `0xDA 0x12`, `0xA8 0x3F`) across separate `display.ssd1306_command()` calls**, as intermediate `STOP` conditions cause `0x12` to be parsed as column shift +32 and leave COM pins in interleaved Sequential mode.
* **Sensor-to-OLED Data Pipeline & Row Layout (Strict Y-Coordinates):**
  * **Header (`y = 0..9`):** `lighting.getBrightness()`, `WiFi.status()`, `g_mic_online`/`g_speaker_online`, `lighting.getCct()`, `power.getBatteryPercent()`/`isCharging()`/`isDirectDc()`.
  * **Line 1 (`y = 12`):** `sensors.getTemperature()`, `sensors.getHumidity()` (BME280 `0x76/0x77`), `sensors.getLux()` (BH1750 `0x23`) — polled every `1000ms`.
  * **Line 2 (`y = 23`):** `sensors.getDistanceCm()` (VL53L0X `0x29`, polled every `60ms`) with posture tags: `< 25cm` (`[CUI SAT! ]` / `[CANH BAO]`), `<= 65cm` (`[CHUAN]`), `<= 100cm` (`[NGOI XA]`), `> 100cm` (`[ROI BAN]`), or `Dist: TOF OFFLINE`.
  * **Line 3 (`y = 34`):** `sensors.isMotionDetected()` / `sensors.isPresence()` (PIR GPIO 7, polled every `60ms`).
  * **Line 4–5 (`y = 45..63`):** `sensors.getSessionSeconds()` + Page 7 progress bar (`x=0, y=56, w=96, h=7`).
* **Power Rail & EMI Safety Thresholds (Mandatory to Prevent OLED Glitches on Breadboard):**
  * **Wi-Fi TX Power:** MUST keep `WiFi.setTxPower(WIFI_POWER_8_5dBm)` and `WiFi.setAutoReconnect(false)` in `src/main.cpp`. On ESP32-S3 SuperMini, TX power `>= 13 dBm` (and default `19.5 dBm`) saturates the ceramic antenna/PA + dips the 3.3V rail, causing 83% Wi-Fi packet loss, LwIP `ENOMEM`, and OLED/I2C EMI glitches.
  * **Speaker Alert Amplitude (MAX98357A on shared rail):** Keep posture alert tone amplitude `<= 0.08` (`0.06..0.08`), overdue alert `<= 0.15`, startup chime `<= 0.25`, use finite `pdMS_TO_TICKS(100)` timeout on `i2s_write()` (NEVER `portMAX_DELAY` to avoid `TG0WDT_SYS_RST`), and call `enforce_hardware_shield()` immediately after alerts.
* **Text Wrap Disabled:** `display.setTextWrap(false);` MUST be kept active. String overflows must never wrap to lower rows or displace neighboring lines.
* **I2C Clock Speed:** MUST remain locked at **100kHz** (`100000`). NEVER increase to 400kHz, as 400kHz corrupts shared bus communications with the VL53L0X ToF sensor and drops GDDRAM data bytes.
* **Wire Re-initialization Guard:** `display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR, false, false)` MUST pass `reset=false, periphBegin=false` to prevent resetting the shared I2C bus while other sensors are communicating.
* **Zero-Button Flashing Guard:** NEVER write `RTC_CNTL_FORCE_DOWNLOAD_BOOT` on ESP32-S3 (causes ROM `IllegalInstruction` crash loop). Flash via `python upload.py` (1200-baud touch / USB reset).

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
* Run `python tests/run_all_tests.py` or `python -m unittest tests/test_oled_display.py` before making any commits. All OLED regression tests and lock integrity assertions must pass 100%.

---

## 🛡️ MANDATORY POST-EDIT & POST-FLASH QUALITY GATES (EVERY CHANGE)

> **CRITICAL INSTRUCTION FOR ALL AI ASSISTANTS / DEVELOPERS:**
> Whenever adding a new feature or modifying existing firmware code in this repository, you **MUST** execute all 3 gates below before concluding:

1. **Gate 1 — Pin, Circuit & Cross-Module Interference Audit (`tests/test_system_integration_guards.py`):**
   * Run `python tests/run_all_tests.py` after EVERY code edit.
   * Verifies zero duplicate GPIO assignments, zero USB (`19/20`)/Flash (`26..32`)/Strapping (`0/45/46`) conflicts, unique I2C addresses, single `Wire.begin()` at `100kHz`, zero `display.display()` calls, atomic OLED shield, Wi-Fi `8.5 dBm` + `setAutoReconnect(false)`, safe speaker alert amplitudes (`<=0.08` / `<=0.15`), zero `portMAX_DELAY` in `i2s_write()`, separated I2S/PWM/UDP resources, `mic_stream_task` Core 1 Priority 1 with `4ms` yield, and zero blocking `delay(>50ms)` in `loop()`.
2. **Gate 2 — ESP32-S3 SuperMini Memory & Flash Budget Audit (`tests/test_esp32_memory_budget.py`):**
   * ESP32-S3 SuperMini has **4MB Flash (`no_ota.csv`, 2.0MB `app0`), 320KB internal DRAM, and NO PSRAM**.
   * Always compile with `python -m platformio run` and confirm **Static DRAM < 60%** (leaving `>= 130KB` free Heap for Wi-Fi AP+STA, WebServer, UDP & FreeRTOS) and **Flash `firmware.bin` < 85%** of `app0`.
   * Keep large assets (`boot_voice_pcm`, Web HTML UI) in Flash `PROGMEM`, and cap `VOICE_RAM_BUFFER_MAX <= 32KB`.
3. **Gate 3 — Post-Flash Live Physical Hardware & Sensor Verification (`tests/verify_hardware_post_flash.py`):**
   * After EVERY flash (`python upload.py`), automatically verify live hardware on `COM3` (no crash/watchdog/I2C Error 263):
     * **VL53L0X (`0x29`):** `hardware_online == true` & valid distance `1..125cm`.
     * **BME280 (`0x76/0x77`):** `hardware_online == true` & plausible temp/humidity/pressure.
     * **PIR (`GPIO 7`):** valid `motion`, `presence`, `session_sec` telemetry.
     * **INA219 (`0x40..0x4F`):** valid voltage/current/percent (or clean USB-C fallback).
     * **OLED SSD1306 (`0x3C`):** `ONLINE` + 3 live `[CAPTURE_OLED]` frames with `5%..45%` lit pixels and active Page 7 progress bar.
   * *Note:* Speaker and Microphone acoustic testing are performed manually by the user; automated verification only inspects their driver online flags.

---

## 🔒 INMP441 MICROPHONE HARDWARE & FIRMWARE PROTECTION RULES

> **CRITICAL INSTRUCTION FOR ALL AI ASSISTANTS / DEVELOPERS:**
> Preserve these firmware and hardware safeguards to prevent MEMS/ADC core damage on the INMP441 microphone (`WS=GPIO 4`, `SCK=GPIO 5`, `SD=GPIO 6`, `L/R=GND`):

### 1. Firmware Protection Invariants (`src/audio/audio_subsystem.h`)
* **Strict Input Lock on `SD` (`GPIO 6`):** Always configure `PIN_MIC_SD` as `GPIO_MODE_INPUT` with `GPIO_PULLDOWN_ONLY` before attaching I2S (`i2s_set_pin`). Never drive `GPIO 6` as `OUTPUT` or leave it with `GPIO_PULLUP_ONLY`.
* **Low-Ringing Clock Drive (`SCK` / `WS`):** Keep `PIN_MIC_SCK` (`GPIO 5`) and `PIN_MIC_WS` (`GPIO 4`) at `GPIO_DRIVE_CAP_0` (~5 mA) to minimize breadboard wire overshoot/ringing on the INMP441 CMOS input diodes.

### 2. Hardware & Wiring Safeguards (Must Remind User Before Any Wiring Change)
* **Strict `3.3V` Supply Only (Absolute Max `3.6V`):** Connect `VDD` exclusively to the `3V3` rail (shared with OLED). Never touch `5V` or `VIN`.
* **No Hot-Plugging:** Always disconnect USB/power before plugging or unplugging any INMP441 wire (prevents reverse-current ESD latch-up).
* **Decoupling Capacitor:** Recommended `100nF` (`104`) ceramic capacitor directly across INMP441 `VDD`–`GND` to absorb 3.3V rail spikes from MAX98357A speaker or Wi-Fi TX bursts.
* **Optional Series Protection Resistors:** `100Ω–220Ω` in series on `SCK`, `WS`, `SD` to limit fault current on breadboard slips and damp ringing.
* **Acoustic Port Care:** Never blow forcefully directly into the MEMS port and keep solder flux/liquids away from the microphone hole.

---

## ⚠️ TEAMWIDE CRITICAL INVARIANTS & REGRESSION GUARDS (DO NOT REINTRODUCE)

> **CRITICAL INSTRUCTION FOR ALL TEAM MEMBERS & AI ASSISTANTS:**
> Every rule below corresponds to a real hardware/firmware failure already diagnosed and fixed on this project. **NEVER revert or bypass these guards** (enforced automatically by `tests/test_system_integration_guards.py` and `tests/run_all_tests.py`):

1. **LED PWM Frequency >= `20.000 Hz` (`src/config/hardware_pins.h`):**
   * **NEVER** lower `PWM_FREQ` to `5000 Hz` or anything `< 16000 Hz` — audible PWM whine leaks directly into the `16 kHz` INMP441 microphone and corrupts voice recognition.
2. **Exact Brightness Restore `> 0%` (`src/lighting_manager.h`):**
   * **NEVER** change `(m_saved_brightness > 0) ? m_saved_brightness : 80` back to `>= 40` — doing so forces low presets (`10%` Ban Đêm, `35%` Thư Giãn) back to `80%` on power-on.
3. **UVLO Protection Order (`src/main.cpp`):**
   * **ALWAYS** run `power.isCritical()` / `power.isLowBattery()` -> `lighting.capBrightness(0/20)` **AFTER** `offline_reflex.update()`, so automatic presence turn-on can never override low-battery protection.
4. **Flash NVS Wear & Charger Calibration (`src/power_manager.h`):**
   * **NEVER** raise the emergency NVS save threshold back to `<= 4.60f` (causes `720 writes/hour` Flash wear during normal battery operation); keep `<= 4.25f || m_state.is_critical`.
   * Keep `V_THRESH_MODULE_CHARGE = 4.48f` and `current_mag < 260.0f` calibrated for the `~155 mA` baseline system load unless a dedicated `CHRG`/`VBUS` GPIO is wired.
5. **Lossless Speaker Audio & Multi-Threaded Server (`src/audio/audio_subsystem.h`, `server/app.py`):**
   * Keep `[VOICE_PULL:]` TCP pull (`/api/tts_pcm` + `ThreadingHTTPServer`) — **NEVER** revert `server/app.py` to single-threaded `HTTPServer` (causes `/api/status` polling to starve `/api/tts_pcm` and mute the speaker).
6. **Mobile Captive Portal Scroll (`src/embedded_web_server.h`, `src/network/captive_portal.h`):**
   * Keep `body` normal scrollable block flow (`touch-action: pan-y`), opaque cards (no `backdrop-filter: blur`), and idle-paused canvas visualizer.
7. **TinyML Offline Noise Rejection & Battery/Wi-Fi Isolation (`src/audio/tinyml_voice.h`, `src/main.cpp`):**
   * **NEVER** lower `g_mic_last_peak >= 750` or `best_val >= 0.78f`, or remove `s_tinyml_active_hits >= 5`, `(best_val - second_val < 0.40f)`, `"noise"` / `"unknown"` rejection, or `memset(s_tinyml_ring, 0, ...)` — prevents room noise (`230–450`) and snack-bag/impulsive crackles from triggering false lamp ON/OFF or causing battery brown-outs.
   * **NEVER** run `tinyml_try_recognize()` while `WiFi.status() == WL_CONNECTED` on pure battery (only allow offline or on external power `power.isDirectDc() || power.isCharging()`, and pause when `lighting.isQrScreenActive()`).
8. **Adaptive Mic VAD, Thermal `80 MHz`, Wi-Fi `802.11b/g` & `[NET_HEAL]` Lock (`src/audio/audio_subsystem.h`, `src/main.cpp`):**
   * **NEVER** revert `mic_stream_task()` to a low fixed VAD threshold (`max_peak >= 320` floods `60 ENOMEM/2s` on evening noise `~330`) or an uncapped noise floor (`1.9x / 1400` locks out normal speech). MUST keep `dyn_peak_thresh = constrain((int)(s_noise_peak * 1.55f), 380, 520)`, `dyn_mae_thresh = constrain((int)(s_noise_mae * 1.55f), 52, 85)`, and **ONLY update `s_noise_peak`/`s_noise_mae` when `max_peak < 380`**.
   * Keep `[NET_HEAL]` UDP self-recovery (`s_enomem_streak >= 8` -> `udp_audio.stop(); udp_audio.begin(UDP_AUDIO_PORT);` + `1500ms` drain, with `50ms / 250ms` light backoff).
   * **NEVER** gate `udp_audio` on `WiFi.softAPgetStationNum() > 0` (lingering phones on `SmartLamp-AI` silently mute the mic); only pause while `lighting.isQrScreenActive()`.
   * **ALWAYS** keep `setCpuFrequencyMhz(80)` in `setup()` (preserves full `80 MHz` APB clock for Wi-Fi/I2S/I2C/PWM while cooling ESP32-S3 SuperMini silicon from `75.3°C` to `~67°C` to prevent thermal RF drift), plus `esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G)`, `WiFi.setSleep(false)`, `esp_wifi_set_ps(WIFI_PS_NONE)`, and `WiFi.setTxPower(WIFI_POWER_8_5dBm)` inside `ARDUINO_EVENT_WIFI_STA_GOT_IP`.
9. **STT Pre-Emphasis, TCP Speaker Full-Sentence Delivery & QR Anti-Banding (`server/app.py`, `src/audio/audio_subsystem.h`, `src/ui/oled_dashboard.h`):**
   * **NEVER** raise `normalize_pcm_for_stt()` pre-emphasis above `0.35` (e.g. `0.65` over-boosts hiss and distorts `"Đèn ơi bật đèn"` into `"đèn led"`).
   * Keep `g_speaker_playing = true;` + `g_udp_backoff_until_ms` BEFORE `client.connect()` and the `500ms` `!client.connected()` drain grace in `stream_audio_from_http_tcp()` (prevents `[TCP AUDIO] HTTP header timeout!` and 1–2 word cutoffs).
   * Keep `SSD1306_SETDISPLAYCLOCKDIV` (`0xD5`) at `0xF0` in `oled_dashboard.h` (eliminates rolling-shutter black bars on phone camera QR scan).
