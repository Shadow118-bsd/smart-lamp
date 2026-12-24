#pragma once
#include <Arduino.h>
#include <Preferences.h>
#include <soc/gpio_reg.h>

/* ======================================================================================
 *   SMART DESK LAMP — MODULE 3: DEVICE / LIGHTING & POWER CONTROLLER
 *   Dual-Channel LEDC PWM (5000Hz, 10-bit), CCT (2700K-6500K), Gamma 2.2 Curve,
 *   Ben Buxton Full-Step FSM Rotary Encoder (KY-040) & Flash NVS Persistence.
 * ====================================================================================== */

// -------------------------------------------------------------
// Ben Buxton Full-Step FSM State Definitions
// -------------------------------------------------------------
#define DIR_NONE      0x0
#define DIR_CW        0x10
#define DIR_CCW       0x20

#define R_START       0x0
#define R_CW_FINAL    0x1
#define R_CW_BEGIN    0x2
#define R_CW_NEXT     0x3
#define R_CCW_BEGIN   0x4
#define R_CCW_FINAL   0x5
#define R_CCW_NEXT    0x6

static const unsigned char ROTARY_TABLE[7][4] DRAM_ATTR = {
  {R_START,    R_CW_BEGIN,  R_CCW_BEGIN, R_START},
  {R_CW_NEXT,  R_START,     R_CW_FINAL,  R_START | DIR_CW},
  {R_CW_NEXT,  R_CW_BEGIN,  R_START,     R_START},
  {R_CW_NEXT,  R_CW_BEGIN,  R_CW_FINAL,  R_START},
  {R_CCW_NEXT, R_START,     R_CCW_BEGIN, R_START},
  {R_CCW_NEXT, R_CCW_FINAL, R_START,     R_START | DIR_CCW},
  {R_CCW_NEXT, R_CCW_FINAL, R_CCW_BEGIN, R_START},
};

struct LampPreset {
    const char* name;
    int brightness;
    int cct;
};

class LightingManager {
public:
    // Hardware Pin Assignments (Locked according to RULE.md)
    static const uint8_t PIN_LED_WARM   = 13; // MOSFET #1 (Vàng Ấm - 2700K)
    static const uint8_t PIN_LED_COOL   = 1;  // MOSFET #2 (Trắng Lạnh - 6500K)
    static const uint8_t PIN_ROTARY_CLK = 2;  // KY-040 CLK
    static const uint8_t PIN_ROTARY_DT  = 3;  // KY-040 DT
    static const uint8_t PIN_ROTARY_SW  = 43; // KY-040 SW (TX pin on ESP32-S3 SuperMini)

    // Hardware Timer Polling Configuration for Rotary Encoder (2 kHz / 500 us)
    static const uint8_t  ROTARY_TIMER_NUM = 0;   // ESP32-S3 Hardware Timer 0
    static const uint64_t ROTARY_POLL_US   = 500; // 500 us periodic sampling

    // Hardware PWM Timer Configuration (LEDC)
    static const uint32_t PWM_FREQ     = 20000; // 20kHz Ultrasonic (Anti-EMI, Anti-Mic Interference, Camera safe)
    static const uint8_t  PWM_RES      = 10;   // 10-bit resolution (0..1023)
    static const uint32_t PWM_MAX_DUTY = 1023;
    static const uint32_t PWM_MIN_DUTY = 80;   // Hardware turn-on threshold (PC817 / LR7843 / LED Vf) calibrated to eliminate deadzone (was 46, now 80)
    static const uint8_t  PWM_CH_WARM  = 2;    // LEDC Channel 2
    static const uint8_t  PWM_CH_COOL  = 3;    // LEDC Channel 3

    // 6 Ergonomic / Clinical Lighting Presets
    static const int MODE_COUNT = 6;

    enum ToastType {
        TOAST_NONE = 0,
        TOAST_QUICK_BRIGHTNESS,
        TOAST_POWER_ON,
        TOAST_POWER_OFF,
        TOAST_SETTINGS_SAVED,
        TOAST_BATTERY_RESET
    };

    typedef void (*ToneCallback)(float freq_hz, uint32_t duration_ms, float volume);
    typedef void (*ResetCallback)();

    LightingManager()
        : m_brightness(0),
          m_saved_brightness(80),
          m_cct(4000),
          m_mode(0),
          m_menu_active(false),
          m_menu_cursor(0),
          m_is_quick_adjust(false),
          m_toast_type(TOAST_NONE),
          m_show_toast_until(0),
          m_oled_need_refresh(true),
          m_tone_cb(nullptr),
          m_reset_cb(nullptr),
          m_btn_last_raw(HIGH),
          m_btn_press_start(0),
          m_btn_is_down(false),
          m_btn_long_fired(false),
          m_btn_vlong_fired(false),
          m_btn_last_change(0),
          m_qr_active(false),
          m_qr_started_ms(0),
          m_pending_single_click(false),
          m_pending_click_ms(0)
    {
        s_instance = this;
    }

    void begin(ToneCallback tone_cb = nullptr, ResetCallback reset_cb = nullptr) {
        m_tone_cb = tone_cb;
        m_reset_cb = reset_cb;

        Serial.println(F("[LIGHTING] Initializing Dual-Channel LED PWM & Rotary Encoder..."));

        // 1. Configure Hardware LEDC Timers & Pins
        ledcSetup(PWM_CH_WARM, PWM_FREQ, PWM_RES);
        ledcAttachPin(PIN_LED_WARM, PWM_CH_WARM);

        ledcSetup(PWM_CH_COOL, PWM_FREQ, PWM_RES);
        ledcAttachPin(PIN_LED_COOL, PWM_CH_COOL);

        // 2. Configure Rotary Pins & Interrupts
        pinMode(PIN_ROTARY_CLK, INPUT_PULLUP);
        pinMode(PIN_ROTARY_DT, INPUT_PULLUP);
        pinMode(PIN_ROTARY_SW, INPUT_PULLUP);

        s_rotary_fsm_state = R_START;
        s_rotary_delta = 0;

        if (s_rotary_timer != nullptr) {
            timerEnd(s_rotary_timer);
            s_rotary_timer = nullptr;
        }
        uint16_t timer_divider = static_cast<uint16_t>(getApbFrequency() / 1000000UL);
        if (timer_divider == 0) timer_divider = 80;
        s_rotary_timer = timerBegin(ROTARY_TIMER_NUM, timer_divider, true);
        if (s_rotary_timer != nullptr) {
            timerAttachInterrupt(s_rotary_timer, isr_rotary_sample, false);
            timerAlarmWrite(s_rotary_timer, ROTARY_POLL_US, true);
            timerAlarmEnable(s_rotary_timer);
        }

        // 3. Load Saved Settings from Flash NVS
        loadFromNvs();

        // 4. Default Boot State: Standby OFF (0%)
        m_brightness = 0;
        applyPwm();

        Serial.printf("[LIGHTING] ONLINE! WARM=GPIO%d, COOL=GPIO%d (20kHz 10-bit) | NVS Mode=%d, CCT=%dK, SavedBr=%d%%\n",
                      PIN_LED_WARM, PIN_LED_COOL, m_mode, m_cct, m_saved_brightness);
    }

    void update() {
        unsigned long now = millis();

        // 1. Process Rotary Rotation Delta from ISR
        int delta = 0;
        if (s_rotary_delta != 0) {
            portENTER_CRITICAL(&s_rotary_mux);
            delta = s_rotary_delta;
            s_rotary_delta = 0;
            portEXIT_CRITICAL(&s_rotary_mux);

            onRotaryTurn(delta);
        }

        // 2. Process Rotary SW Button with Debounce
        int raw_sw = digitalRead(PIN_ROTARY_SW);
        if (raw_sw != m_btn_last_raw && (now - m_btn_last_change > 30)) {
            m_btn_last_change = now;
            m_btn_last_raw = raw_sw;

            if (raw_sw == LOW) {
                // Button Pressed Down
                m_btn_is_down = true;
                m_btn_press_start = now;
                m_btn_long_fired = false;
                m_btn_vlong_fired = false;
            } else {
                // Button Released (Check for Short Click)
                if (m_btn_is_down && !m_btn_long_fired && !m_btn_vlong_fired) {
                    onButtonClick();
                }
                m_btn_is_down = false;
                m_btn_long_fired = false;
                m_btn_vlong_fired = false;
            }
        }

        // 3. Process Long Press (>= 1000ms / 1.0s) & Very Long Press (>= 3000ms / 3.0s)
        if (m_btn_is_down) {
            if (!m_btn_long_fired && (now - m_btn_press_start >= 1000)) {
                m_btn_long_fired = true;
                onButtonLongPress();
            }
            if (!m_btn_vlong_fired && (now - m_btn_press_start >= 3000)) {
                m_btn_vlong_fired = true;
                onButtonVeryLongPress();
            }
        }

        // 4. Commit delayed Single-Click if no second click arrived within 380ms
        if (m_pending_single_click && !m_btn_is_down && (now - m_pending_click_ms >= DOUBLE_CLICK_WINDOW_MS)) {
            m_pending_single_click = false;
            if (!m_menu_active && !m_qr_active) {
                togglePower();
            }
        }
        // QR Screen stays persistently displayed until user clicks the rotary button once to return to Home.
    }

    // Mathematical Optical Core: Gamma 2.2 Curve & CCT Kelvin Mixing with Deadzone Compensation
    void applyPwm() {
        if (m_brightness == 0) {
            // Standby OFF: Cut all duty to zero
            ledcWrite(PWM_CH_WARM, 0);
            ledcWrite(PWM_CH_COOL, 0);
            return;
        }

        // Gamma 2.2 Photometric Curve: Eliminates harsh stepping in low light
        float normalized_b = (float)m_brightness / 100.0f;
        float gamma_val = powf(normalized_b, 2.2f);

        // CCT Kelvin Mixing (Physical Range: 2700K .. 6500K)
        float cool_ratio = (float)(m_cct - 2700) / (6500.0f - 2700.0f);
        cool_ratio = constrain(cool_ratio, 0.0f, 1.0f);
        float warm_ratio = 1.0f - cool_ratio;

        float target_warm = warm_ratio * (float)PWM_MAX_DUTY;
        float target_cool = cool_ratio * (float)PWM_MAX_DUTY;

        uint32_t duty_warm = 0;
        uint32_t duty_cool = 0;

        if (target_warm >= (float)PWM_MIN_DUTY) {
            duty_warm = (uint32_t)roundf((float)PWM_MIN_DUTY + gamma_val * (target_warm - (float)PWM_MIN_DUTY));
            if (duty_warm > PWM_MAX_DUTY) duty_warm = PWM_MAX_DUTY;
        }

        if (target_cool >= (float)PWM_MIN_DUTY) {
            duty_cool = (uint32_t)roundf((float)PWM_MIN_DUTY + gamma_val * (target_cool - (float)PWM_MIN_DUTY));
            if (duty_cool > PWM_MAX_DUTY) duty_cool = PWM_MAX_DUTY;
        }

        ledcWrite(PWM_CH_WARM, duty_warm);
        ledcWrite(PWM_CH_COOL, duty_cool);
    }

    // Toggle Power: Turn lamp ON (restore saved state) or OFF (save current state & 0% Standby)
    void togglePower() {
        if (m_brightness > 0) {
            // Lamp is currently ON -> TURN OFF
            m_saved_brightness = m_brightness;
            m_brightness = 0;
            saveToNvs();
            applyPwm();

            m_is_quick_adjust = false;
            m_toast_type = TOAST_POWER_OFF;
            m_show_toast_until = millis() + 1000;
            m_oled_need_refresh = true;

            if (m_tone_cb) m_tone_cb(600.0f, 40, 0.15f);
            Serial.printf("[LIGHTING] POWER OFF (Saved Brightness: %d%%)\n", m_saved_brightness);
        } else {
            // Lamp is currently OFF -> TURN ON
            m_brightness = (m_saved_brightness > 0) ? m_saved_brightness : 80;
            applyPwm();

            m_is_quick_adjust = false;
            m_toast_type = TOAST_POWER_ON;
            m_show_toast_until = millis() + 1000;
            m_oled_need_refresh = true;

            if (m_tone_cb) m_tone_cb(1200.0f, 40, 0.20f);
            Serial.printf("[LIGHTING] POWER ON -> Restored: %d%%, %dK, Mode: %s\n",
                          m_brightness, m_cct, getPreset(m_mode).name);
        }
    }

    // Set Lamp State directly (used by online commands or external events)
    void setLampState(int power, int brightness, int cct, int mode, bool commitNvs = true) {
        if (power == 0) {
            if (m_brightness > 0) m_saved_brightness = m_brightness;
            m_brightness = 0;
            m_toast_type = TOAST_POWER_OFF;
        } else {
            m_brightness = constrain(brightness, 1, 100);
            m_saved_brightness = m_brightness;
            m_toast_type = TOAST_POWER_ON;
        }
        m_cct = constrain(cct, 2700, 6500);
        m_mode = constrain(mode, 0, MODE_COUNT - 1);

        applyPwm();

        if (commitNvs) {
            saveToNvs();
            m_toast_type = TOAST_SETTINGS_SAVED;
            m_show_toast_until = millis() + 1200;
        } else {
            // Programmatic or automatic sensor reflex: do not obstruct OLED dashboard with toast
            m_show_toast_until = 0;
        }

        m_is_quick_adjust = false;
        m_oled_need_refresh = true;

        Serial.printf("[LIGHTING] SET STATE: Pwr=%d, Br=%d%%, CCT=%dK, Mode=%d (NVS Commit: %s)\n",
                      power, m_brightness, m_cct, m_mode, commitNvs ? "YES" : "NO");
    }

    // Flash NVS Non-Volatile Persistence
    void capBrightness(int max_br) {
        if (m_brightness > max_br) {
            m_brightness = max_br;
            applyPwm();
            m_oled_need_refresh = true;
        }
    }

    void loadFromNvs() {
        m_prefs.begin("smart_lamp", false);
        m_mode = m_prefs.getInt("mode", 0);
        m_cct = m_prefs.getInt("cct", 4000);
        m_saved_brightness = m_prefs.getInt("brightness", 80);

        m_mode = constrain(m_mode, 0, MODE_COUNT - 1);
        m_cct = constrain(m_cct, 2700, 6500);
        m_saved_brightness = constrain(m_saved_brightness, 1, 100);
        m_prefs.end();
    }

    void saveToNvs() {
        m_prefs.begin("smart_lamp", false);
        m_prefs.putInt("mode", m_mode);
        m_prefs.putInt("cct", m_cct);
        if (m_brightness > 0) {
            m_prefs.putInt("brightness", m_brightness);
        } else if (m_saved_brightness > 0) {
            m_prefs.putInt("brightness", m_saved_brightness);
        }
        m_prefs.end();
        Serial.printf("[LIGHTING NVS] Committed: Mode=%d, CCT=%dK, Br=%d%%\n",
                      m_mode, m_cct, (m_brightness > 0) ? m_brightness : m_saved_brightness);
    }

    // Public Getters for OLED & Coordinator integration
    int getBrightness() const { return m_brightness; }
    int getSavedBrightness() const { return m_saved_brightness; }
    int getCct() const { return m_cct; }
    int getMode() const { return m_mode; }
    bool isMenuActive() const { return m_menu_active; }
    bool isQrScreenActive() const { return m_qr_active; }
    void setQrScreenActive(bool active) {
        m_qr_active = active;
        m_pending_single_click = false;
        if (active) {
            m_menu_active = false;
            m_is_quick_adjust = false;
            m_qr_started_ms = millis();
        }
        m_oled_need_refresh = true;
    }
    int getMenuCursor() const { return m_menu_cursor; }
    bool isQuickAdjust() const { return m_is_quick_adjust; }
    ToastType getToastType() const { return m_toast_type; }
    unsigned long getShowToastUntil() const { return m_show_toast_until; }
    bool needDisplayRefresh() const { return m_oled_need_refresh; }
    void clearDisplayRefresh() { m_oled_need_refresh = false; }
    void requestDisplayRefresh() { m_oled_need_refresh = true; }

    static const LampPreset& getPreset(int idx) {
        static const LampPreset s_presets[MODE_COUNT] = {
            {"Hoc Tap",   80, 5000},  // 0: Học Tập
            {"Doc Sach",  70, 4000},  // 1: Đọc Sách
            {"May Tinh",  40, 4000},  // 2: Máy Tính
            {"Thu Gian",  35, 3000},  // 3: Thư Giãn
            {"Ban Dem",   10, 2700},  // 4: Ban Đêm
            {"Thu Cong",  80, 4000}   // 5: Thủ Công
        };
        int safe_idx = constrain(idx, 0, MODE_COUNT - 1);
        return s_presets[safe_idx];
    }

private:
    int m_brightness;
    int m_saved_brightness;
    int m_cct;
    int m_mode;

    bool m_menu_active;
    int  m_menu_cursor; // 0: Độ sáng, 1: Nhiệt màu, 2: Chế độ
    bool m_is_quick_adjust;
    ToastType m_toast_type;
    unsigned long m_show_toast_until;
    bool m_oled_need_refresh;

    ToneCallback m_tone_cb;
    ResetCallback m_reset_cb;
    bool m_btn_vlong_fired;
    Preferences  m_prefs;

    // Button Debounce & Timing
    bool m_btn_last_raw;
    unsigned long m_btn_press_start;
    bool m_btn_is_down;
    bool m_btn_long_fired;
    unsigned long m_btn_last_change;

    // On-Demand Wi-Fi QR Screen & Double-Click State
    bool m_qr_active;
    unsigned long m_qr_started_ms;
    bool m_pending_single_click;
    unsigned long m_pending_click_ms;
    static const unsigned long DOUBLE_CLICK_WINDOW_MS = 380;
    static const unsigned long QR_AUTO_EXIT_MS = 60000;

    // -------------------------------------------------------------
    // Ben Buxton Full-Step FSM Table
    // -------------------------------------------------------------
    static volatile int s_rotary_delta;
    static volatile uint8_t s_rotary_fsm_state;
    static LightingManager* s_instance;
    static hw_timer_t* s_rotary_timer;
    static portMUX_TYPE s_rotary_mux;

    static void isr_rotary_sample() {
        const uint32_t gpio_state = REG_READ(GPIO_IN_REG);
        const uint8_t clk = (gpio_state >> PIN_ROTARY_CLK) & 1U;
        const uint8_t dt = (gpio_state >> PIN_ROTARY_DT) & 1U;
        const uint8_t pinstate = (clk << 1) | dt;
        const uint8_t next = ROTARY_TABLE[s_rotary_fsm_state & 0x0F][pinstate];
        s_rotary_fsm_state = next;
        const uint8_t result = next & 0x30;
        if (result == DIR_CW) {
            portENTER_CRITICAL_ISR(&s_rotary_mux);
            s_rotary_delta += 1;
            portEXIT_CRITICAL_ISR(&s_rotary_mux);
        } else if (result == DIR_CCW) {
            portENTER_CRITICAL_ISR(&s_rotary_mux);
            s_rotary_delta -= 1;
            portEXIT_CRITICAL_ISR(&s_rotary_mux);
        }
    }

    // Thao tác Click: Ở màn QR = Thoát về Home; Ở Home = Single-Click Bật/Tắt, Double-Click mở QR; Ở Menu = Đổi Cursor
    void onButtonClick() {
        if (m_qr_active) {
            // Đang ở màn QR: Nhấn 1 lần -> Quay ngay về màn hình chính
            m_qr_active = false;
            m_pending_single_click = false;
            m_oled_need_refresh = true;
            if (m_tone_cb) m_tone_cb(900.0f, 30, 0.08f);
            Serial.println(F("[ROTARY] Single-Click on QR Screen -> Returning to Home."));
            return;
        }

        if (!m_menu_active) {
            // Ở màn hình Home: Kiểm tra Double-Click (2 lần liên tiếp trong 380ms) -> Mở màn QR
            if (m_pending_single_click) {
                m_pending_single_click = false;
                m_qr_active = true;
                m_qr_started_ms = millis();
                m_is_quick_adjust = false;
                m_oled_need_refresh = true;
                if (m_tone_cb) m_tone_cb(1318.5f, 40, 0.08f);
                Serial.println(F("[ROTARY] Double-Click -> Opened Wi-Fi QR Screen!"));
            } else {
                // Chờ 380ms xem có cú bấm thứ 2 không; nếu không -> togglePower() trong update()
                m_pending_single_click = true;
                m_pending_click_ms = millis();
            }
        } else {
            // Ở trong Menu: Click = Chuyển mục cài đặt (Cursor 0 -> 1 -> 2 -> 0)
            m_menu_cursor = (m_menu_cursor + 1) % 3;
            if (m_tone_cb) m_tone_cb(1200.0f, 30, 0.08f);
            Serial.printf("[ROTARY] Cursor -> %d (%s)\n",
                          m_menu_cursor,
                          (m_menu_cursor == 0) ? "Do sang" : (m_menu_cursor == 1) ? "Nhiet mau" : "Che do");
            m_oled_need_refresh = true;
        }
    }

    // Thao tác Long Press (>= 1.0s): Ở Home = Mở Menu; Ở Menu = Lưu NVS & Thoát Menu
    void onButtonLongPress() {
        if (m_qr_active) return; // Giữ màn QR cho tới khi bấm 1 lần để thoát
        if (!m_menu_active) {
            // Ở Home: Nhấn giữ 1s -> Mở Menu cài đặt
            m_menu_active = true;
            m_menu_cursor = 0;
            if (m_tone_cb) m_tone_cb(1000.0f, 40, 0.08f);
            m_oled_need_refresh = true;
            Serial.println(F("[ROTARY] Menu Opened via Long-Press (1.0s). Cursor at: Do sang"));
        } else {
            // Ở trong Menu: Nhấn giữ 1s -> Lưu NVS vĩnh viễn & Thoát Menu
            m_menu_active = false;
            m_is_quick_adjust = false;
            m_toast_type = TOAST_SETTINGS_SAVED;
            m_show_toast_until = millis() + 1200; // Thông báo "DA LUU CAI DAT" trong 1.2s

            saveToNvs();
            applyPwm();

            if (m_tone_cb) {
                m_tone_cb(880.0f, 50, 0.08f);
                delay(15);
                m_tone_cb(1318.5f, 80, 0.08f); // Chuông đôi êm dịu, bảo vệ nguồn 3.3V cho OLED
            }

            m_oled_need_refresh = true;
            Serial.printf("[ROTARY] SETTINGS SAVED TO NVS: Br=%d%%, CCT=%dK, Mode=%s\n",
                          m_brightness, m_cct, getPreset(m_mode).name);
        }
    }

    // Thao tác Very Long Press (>= 3.0s): Calibrate pin 100% / Reset bộ đếm xả pin
    void onButtonVeryLongPress() {
        m_menu_active = false;
        m_is_quick_adjust = false;
        m_toast_type = TOAST_BATTERY_RESET;
        m_show_toast_until = millis() + 1800; // Toast thông báo 1.8s
        m_oled_need_refresh = true;

        if (m_reset_cb) {
            m_reset_cb();
        }

        if (m_tone_cb) {
            m_tone_cb(1500.0f, 60, 0.25f);
            delay(30);
            m_tone_cb(2000.0f, 120, 0.25f);
        }
        Serial.println(F("[ROTARY] VERY LONG PRESS (3s) -> BATTERY DISCHARGE TEST RESET / FULL CALIBRATION!"));
    }

    // Thao tác Xoay núm vặn
    void onRotaryTurn(int dir) {
        if (m_qr_active) return; // Đang mở màn hình QR: bỏ qua xoay để tránh chỉnh đèn nhầm
        if (!m_menu_active) {
            // Ở màn hình Home: Quick Adjust độ sáng trực tiếp
            if (m_brightness == 0 && dir > 0) {
                // Đèn đang tắt, xoay CW -> Bật đèn lên 5%
                m_brightness = 5;
            } else {
                m_brightness = constrain(m_brightness + (dir * 5), 0, 100);
            }
            if (m_brightness > 0) m_saved_brightness = m_brightness;
            m_mode = 5; // Tự động chuyển mode sang Thủ Công

            applyPwm();
            m_is_quick_adjust = true;
            m_toast_type = TOAST_QUICK_BRIGHTNESS;
            m_show_toast_until = millis() + 900; // Toast 900ms
            m_oled_need_refresh = true;

            Serial.printf("[ROTARY FAST] Brightness: %d%%\n", m_brightness);
            return;
        }

        // Ở trong Menu: Điều chỉnh theo con trỏ Cursor
        m_is_quick_adjust = false;
        if (m_menu_cursor == 0) {
            // Chỉnh Độ Sáng (±5%)
            m_brightness = constrain(m_brightness + (dir * 5), 0, 100);
            if (m_brightness > 0) m_saved_brightness = m_brightness;
            m_mode = 5;
            Serial.printf("[ROTARY MENU] Brightness: %d%%\n", m_brightness);
        } else if (m_menu_cursor == 1) {
            // Chỉnh Nhiệt Màu (±200K, dải 2700K - 6500K)
            m_cct = constrain(m_cct + (dir * 200), 2700, 6500);
            m_mode = 5;
            Serial.printf("[ROTARY MENU] CCT: %dK\n", m_cct);
        } else if (m_menu_cursor == 2) {
            // Chuyển 6 Chế độ Presets
            int m = m_mode + dir;
            while (m < 0) m += MODE_COUNT;
            m_mode = m % MODE_COUNT;

            if (m_mode != 5) {
                m_brightness = getPreset(m_mode).brightness;
                m_cct = getPreset(m_mode).cct;
                m_saved_brightness = m_brightness;
            }
            Serial.printf("[ROTARY MENU] Preset: %s (%d%%, %dK)\n",
                          getPreset(m_mode).name, m_brightness, m_cct);
        }

        applyPwm();
        m_oled_need_refresh = true;
    }
};

// Static member variable definitions
__attribute__((weak)) volatile int LightingManager::s_rotary_delta DRAM_ATTR = 0;
__attribute__((weak)) volatile uint8_t LightingManager::s_rotary_fsm_state DRAM_ATTR = 0;
__attribute__((weak)) LightingManager* LightingManager::s_instance DRAM_ATTR = nullptr;
__attribute__((weak)) hw_timer_t* LightingManager::s_rotary_timer = nullptr;
__attribute__((weak)) portMUX_TYPE LightingManager::s_rotary_mux = portMUX_INITIALIZER_UNLOCKED;
