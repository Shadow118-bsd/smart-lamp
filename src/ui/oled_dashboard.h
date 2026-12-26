#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <WiFi.h>
#include "../config/hardware_pins.h"
#include "../sensors_manager.h"
#include "../lighting_manager.h"
#include "../power_manager.h"
#include "wifi_qr_bitmap.h"

/*
 * ======================================================================================
 *   SMART DESK LAMP — OLED SSD1306 DASHBOARD SUBSYSTEM (128x64)
 *   Lock clkDuring and clkAfter strictly to 100kHz to eliminate I2C bus collision
 *   and GDDRAM 8-pixel horizontal shift. Max characters per row <= 20.
 * ======================================================================================
 */

extern SensorsManager sensors;
extern LightingManager lighting;
extern PowerManager power;
extern bool g_speaker_online;
extern bool g_mic_online;
extern volatile bool g_mic_active_listening;

extern Adafruit_SSD1306 display;
extern bool g_oled_online;
extern bool g_home_wifi_ok;
extern IPAddress g_home_wifi_ip;

// Explicit OLED Screen Mode ID (prevents 0xAE blanking during normal in-screen telemetry updates!)
enum OledScreenMode : uint8_t {
    OLED_SCREEN_NONE = 0,
    OLED_SCREEN_BOOT,
    OLED_SCREEN_MAIN,
    OLED_SCREEN_MENU,
    OLED_SCREEN_SAVED,
    OLED_SCREEN_QR
};

// Self-Healing OLED Charge-Pump Watchdog & Differential Shadow Buffer (Zero-Wipe Instant Switch)
static bool s_oled_i2c_fault = false;
static unsigned long s_last_oled_cp_kick_ms = 0;
static uint8_t s_oled_shadow[1024] = {0};
static bool s_oled_shadow_valid = false;
static OledScreenMode s_last_oled_screen = OLED_SCREEN_NONE;
static unsigned long s_last_oled_full_sync_ms = 0;

// Solid Zig-Zag Lightning Bolt (Iconic Sharp Shelf Design)
inline void draw_lightning_bolt(int x, int y) {
    display.drawFastHLine(x + 3, y + 0, 2, SSD1306_WHITE);
    display.drawFastHLine(x + 2, y + 1, 2, SSD1306_WHITE);
    display.drawFastHLine(x + 1, y + 2, 3, SSD1306_WHITE);
    display.drawFastHLine(x + 0, y + 3, 6, SSD1306_WHITE); // Sharp knife shelf
    display.drawFastHLine(x + 3, y + 4, 3, SSD1306_WHITE);
    display.drawFastHLine(x + 2, y + 5, 2, SSD1306_WHITE);
    display.drawFastHLine(x + 1, y + 6, 2, SSD1306_WHITE);
    display.drawPixel(x + 1, y + 7, SSD1306_WHITE);
}

// ============================================================================
// CHARGE-PUMP SELF-HEAL MICRO-PULSE (0.45ms atomic OFF -> 0x8D 0x14 -> ON)
// Revives SSD1306 if a silent breadboard brown-out or ESD spike tripped the
// internal DC-DC charge pump while 0xAF remained latched. Completely invisible
// to the eye (37x shorter than one 60Hz display frame) and never hammered at 6Hz!
// ============================================================================
inline void reengage_oled_charge_pump() {
    Wire.beginTransmission(OLED_I2C_ADDR);
    Wire.write(0x00);                        // Co = 0, D/C = 0 (Command Stream)
    Wire.write(SSD1306_DISPLAYOFF);          // 0xAE: Clean OFF transition required by SSD1306 datasheet
    Wire.write(SSD1306_CHARGEPUMP);          // 0x8D: Charge Pump Setting
    Wire.write(0x14);                        // 0x14: Enable internal VCC charge pump
    Wire.write(SSD1306_DISPLAYON);           // 0xAF: Turn panel right back ON (total tx ~0.45ms)
    if (Wire.endTransmission() == 0) {
        s_oled_i2c_fault = false;
        s_last_oled_cp_kick_ms = millis();
    }
}

// ============================================================================
// HEXA HARDWARE DEFENSE SHIELD (ATOMIC SINGLE-TRANSACTION COMMAND STREAM)
// Pairs all double-byte commands without intermediate STOP and restores EVERY
// visual register (Clock, Precharge, VCOMH, Contrast, Fade-Out OFF) so random
// I2C noise or micro-brownouts can NEVER leave the OLED panel black!
// ============================================================================
inline void enforce_hardware_shield() {
    Wire.beginTransmission(OLED_I2C_ADDR);
    Wire.write(0x00);                        // Co = 0, D/C = 0 (Command Stream)
    Wire.write(SSD1306_DISPLAYALLON_RESUME); // 0xA4: Force release from 0xA5 white screen latch
    Wire.write(SSD1306_NORMALDISPLAY);       // 0xA6: Force normal non-inverted display
    Wire.write(SSD1306_DEACTIVATE_SCROLL);   // 0x2E: Force kill continuous scroll
    Wire.write(0x23);                        // 0x23: Set Fade-Out and Blinking
    Wire.write(0x00);                        // 0x00: Disable Fade-Out/Blinking (prevents silent fade-to-black!)
    Wire.write(SSD1306_MEMORYMODE);          // 0x20: Memory Addressing Mode
    Wire.write(0x02);                        // 0x02: Page Addressing Mode (quarantines each 8px row!)
    Wire.write(SSD1306_SETSTARTLINE | 0x00); // 0x40: Hardware line anchor Start Line 0
    Wire.write(SSD1306_SEGREMAP | 0x01);     // 0xA1: Segment Re-map
    Wire.write(SSD1306_COMSCANDEC);          // 0xC8: COM Output Scan Direction
    Wire.write(SSD1306_SETDISPLAYOFFSET);    // 0xD3: Set vertical display offset
    Wire.write(0x00);                        // 0x00: Parameter for 0xD3 (offset = 0)
    Wire.write(SSD1306_SETCOMPINS);          // 0xDA: Hardware COM Pins Configuration
    Wire.write(0x12);                        // 0x12: Parameter for 0xDA (Alternative COM, 128x64)
    Wire.write(SSD1306_SETMULTIPLEX);        // 0xA8: Set Multiplex Ratio
    Wire.write(0x3F);                        // 0x3F: Parameter for 0xA8 (64 MUX scanlines)
    Wire.write(SSD1306_SETDISPLAYCLOCKDIV);  // 0xD5: Display Clock Divide / Oscillator Freq
    Wire.write(0xF0);                        // 0xF0: Max oscillator freq (eliminates camera rolling-shutter banding on QR scan!)
    Wire.write(SSD1306_SETPRECHARGE);        // 0xD9: Pre-Charge Period
    Wire.write(0xF1);                        // 0xF1: Required for internal charge pump brightness!
    Wire.write(SSD1306_SETVCOMDETECT);       // 0xDB: VCOMH Deselect Level
    Wire.write(0x40);                        // 0x40: Standard brightness VCOMH
    Wire.write(SSD1306_SETCONTRAST);         // 0x81: Contrast Control
    Wire.write(0xCF);                        // 0xCF: High contrast (prevents black screen from contrast=0!)
    Wire.write(SSD1306_DISPLAYON);           // 0xAF: Ensure Display ON
    if (Wire.endTransmission() != 0) {
        s_oled_i2c_fault = true;
    }
}

// ============================================================================
// ATOMIC PAGE-ANCHORED DISPLAY FLUSH (REPLACES Adafruit_SSD1306::display())
// Eliminates Adafruit_SSD1306::display()'s split 0x21 [STOP] 0x00 [STOP] 0x7F
// command sequence, uses differential dirty-page updates for ultra-fast in-place
// edits (~15-35ms), and blanks panel atomically (0xAE -> flush -> 0xAF) ONLY on
// full-screen switches (Main <-> Menu <-> Saved <-> QR) so screens snap cleanly
// in ONE frame with ZERO top-to-bottom rolling/scrolling wipe effect!
// ============================================================================
inline void atomic_display_flush(OledScreenMode screen_mode = OLED_SCREEN_MAIN, bool force_full = false) {
    uint8_t* buf = display.getBuffer();
    if (!buf) return;

    unsigned long now = millis();
    bool cp_kicked = false;

    // Self-heal charge pump if an I2C fault occurred OR every 15s background watchdog (0.45ms invisible pulse)
    if (s_oled_i2c_fault || (now - s_last_oled_cp_kick_ms >= 15000)) {
        reengage_oled_charge_pump();
        cp_kicked = true;
    }

    // Detect explicit full-screen switch (e.g. MAIN <-> MENU <-> SAVED <-> QR)
    bool screen_switched = (s_oled_shadow_valid &&
                            screen_mode != OLED_SCREEN_NONE &&
                            s_last_oled_screen != OLED_SCREEN_NONE &&
                            screen_mode != s_last_oled_screen);

    // Determine which 8px pages actually changed since last flush
    bool periodic_resync = force_full || screen_switched || !s_oled_shadow_valid || cp_kicked || (now - s_last_oled_full_sync_ms >= 5000);
    uint8_t dirty_mask = 0;
    for (uint8_t page = 0; page < 8; page++) {
        bool changed = !s_oled_shadow_valid || (memcmp(&buf[page * 128], &s_oled_shadow[page * 128], 128) != 0);
        if (changed || periodic_resync) dirty_mask |= (uint8_t)(1U << page);
    }

    // Fast path: nothing changed and not due for periodic resync -> keep hardware shield locked & exit cleanly
    if (dirty_mask == 0) {
        enforce_hardware_shield();
        return;
    }

    // Zero-Wipe Instant Cut: ONLY blank panel (0xAE) on explicit screen switches (MAIN <-> MENU <-> SAVED <-> QR).
    // In-screen live telemetry updates (clock ticks, distance, PIR, menu edits) NEVER send 0xAE -> ZERO black blinks!
    bool instant_cut = screen_switched;
    if (instant_cut) {
        Wire.beginTransmission(OLED_I2C_ADDR);
        Wire.write(0x00);               // Command stream
        Wire.write(SSD1306_DISPLAYOFF); // 0xAE: Hide mid-transfer scanout -> ZERO top-to-bottom rolling wipe!
        Wire.endTransmission();
    } else {
        enforce_hardware_shield();
    }

    for (uint8_t page = 0; page < 8; page++) {
        if ((dirty_mask & (uint8_t)(1U << page)) == 0) continue;

        // 1. Atomic Page + Col 0 + Vertical Line Anchor for left half (cols 0..63)
        Wire.beginTransmission(OLED_I2C_ADDR);
        Wire.write(0x00);                        // Command stream
        Wire.write(SSD1306_MEMORYMODE);          // 0x20: Memory Addressing Mode
        Wire.write(0x02);                        // 0x02: Page Addressing Mode
        Wire.write(SSD1306_SETSTARTLINE | 0x00); // 0x40: Lock Start Line to 0
        Wire.write(SSD1306_SETDISPLAYOFFSET);    // 0xD3: Lock Display Offset to 0
        Wire.write(0x00);                        // 0x00
        Wire.write(0xB0 | page);                 // 0xB0..0xB7: Page Start Address
        Wire.write(0x00);                        // 0x00: Lower Column Start Address = 0
        Wire.write(0x10);                        // 0x10: Higher Column Start Address = 0
        Wire.endTransmission();

        Wire.beginTransmission(OLED_I2C_ADDR);
        Wire.write(0x40);                        // Data stream
        Wire.write(&buf[page * 128], 64);
        Wire.endTransmission();

        // 2. Atomic Page + Col 64 Anchor for right half (cols 64..127)
        Wire.beginTransmission(OLED_I2C_ADDR);
        Wire.write(0x00);                        // Command stream
        Wire.write(0xB0 | page);                 // 0xB0..0xB7: Re-confirm Page Start Address
        Wire.write(0x00);                        // 0x00: Lower nibble of col 64
        Wire.write(0x14);                        // 0x14: Higher nibble of col 64 (0x10 | 0x04)
        Wire.endTransmission();

        Wire.beginTransmission(OLED_I2C_ADDR);
        Wire.write(0x40);                        // Data stream
        Wire.write(&buf[page * 128 + 64], 64);
        Wire.endTransmission();

        memcpy(&s_oled_shadow[page * 128], &buf[page * 128], 128);
    }

    s_oled_shadow_valid = true;
    if (screen_mode != OLED_SCREEN_NONE) {
        s_last_oled_screen = screen_mode;
    }
    if (periodic_resync) {
        s_last_oled_full_sync_ms = now;
    }

    // Re-anchor all registers & atomically turn panel ON (0xAF) revealing the entire new screen in 1 instant frame!
    enforce_hardware_shield();
}

inline void show_boot_screen() {
    if (!g_oled_online) return;
    enforce_hardware_shield();
    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);
    display.setCursor(18, 12);
    display.println(F("SMART DESK LAMP"));
    display.drawFastHLine(10, 24, 108, SSD1306_WHITE);
    display.setCursor(12, 34);
    display.println(F("SYSTEM BOOTING..."));
    display.setCursor(16, 48);
    display.println(F("AI SENSORS INIT"));
    atomic_display_flush(OLED_SCREEN_BOOT);
}

inline void show_boot_voice_screen() {
    if (!g_oled_online) return;
    enforce_hardware_shield();
    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);
    display.setCursor(18, 10);
    display.println(F("SMART DESK LAMP"));
    display.drawFastHLine(10, 22, 108, SSD1306_WHITE);
    display.setCursor(16, 32);
    display.println(F("CHAO BAN!"));
    display.setCursor(8, 48);
    display.println(F("Tro ly den thong minh"));
    atomic_display_flush(OLED_SCREEN_BOOT);
}

inline void draw_menu_screen() {
    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextWrap(false);
    enforce_hardware_shield();

    // Header (y = 0..9)
    display.setTextSize(1);
    display.setCursor(16, 0);
    display.print(F("CAI DAT HE THONG"));
    display.drawFastHLine(0, 9, 128, SSD1306_WHITE);

    // Line 0 (y = 14): Do sang (Starts at x = 0 to prevent overflow)
    display.setCursor(0, 14);
    if (lighting.getMenuCursor() == 0) {
        display.print(F("->Do sang  : "));
    } else {
        display.print(F("  Do sang  : "));
    }
    if (lighting.getBrightness() == 0) {
        display.print(F("0% (TAT)"));
    } else {
        display.printf("%d%%", lighting.getBrightness());
    }

    // Line 1 (y = 26): Nhiet mau (Starts at x = 0)
    display.setCursor(0, 26);
    if (lighting.getMenuCursor() == 1) {
        display.print(F("->Nhiet mau: "));
    } else {
        display.print(F("  Nhiet mau: "));
    }
    display.printf("%dK", lighting.getCct());

    // Line 2 (y = 38): Che do (Starts at x = 0, snug padding so no text spills)
    display.setCursor(0, 38);
    if (lighting.getMenuCursor() == 2) {
        display.print(F("->Che do  : "));
    } else {
        display.print(F("  Che do  : "));
    }
    display.print(LightingManager::getPreset(lighting.getMode()).name);

    // Footer divider (y = 50)
    display.drawFastHLine(0, 50, 128, SSD1306_WHITE);

    // Footer guide (y = 54)
    display.setCursor(2, 54);
    display.print(F("Xoay:Chinh | Giu:Luu"));

    atomic_display_flush(OLED_SCREEN_MENU);
}

inline void draw_save_toast() {
    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.drawRoundRect(4, 4, 120, 56, 4, SSD1306_WHITE);
    display.drawRoundRect(6, 6, 116, 52, 2, SSD1306_WHITE);

    display.setTextSize(1);
    LightingManager::ToastType tt = lighting.getToastType();

    if (tt == LightingManager::TOAST_QUICK_BRIGHTNESS) {
        display.setCursor(18, 14);
        display.print(F("CHINH DO SANG"));
        display.drawFastHLine(14, 26, 100, SSD1306_WHITE);
        display.setCursor(14, 32);
        display.printf("Muc sang: %d%%", lighting.getBrightness());
        display.drawRect(14, 44, 100, 6, SSD1306_WHITE);
        int b_w = (lighting.getBrightness() * 98) / 100;
        if (b_w > 0) display.fillRect(15, 45, b_w, 4, SSD1306_WHITE);
    } else if (tt == LightingManager::TOAST_POWER_ON) {
        display.setCursor(26, 14);
        display.print(F("BAT DEN (ON)"));
        display.drawFastHLine(14, 26, 100, SSD1306_WHITE);
        display.setCursor(14, 32);
        display.printf("Sang:%d%% | %dK", lighting.getBrightness(), lighting.getCct());
        display.setCursor(14, 44);
        display.printf("Che do: %s", LightingManager::getPreset(lighting.getMode()).name);
    } else if (tt == LightingManager::TOAST_POWER_OFF) {
        display.setCursor(24, 14);
        display.print(F("TAT DEN (OFF)"));
        display.drawFastHLine(14, 26, 100, SSD1306_WHITE);
        display.setCursor(14, 32);
        display.print(F("Che do: STANDBY"));
        display.setCursor(14, 44);
        display.printf("Ghi nho: %d%%", lighting.getSavedBrightness());
    } else if (tt == LightingManager::TOAST_BATTERY_RESET) {
        display.setCursor(14, 14);
        display.print(F("CALIBRATE PIN 100%"));
        display.drawFastHLine(14, 26, 100, SSD1306_WHITE);
        display.setCursor(14, 32);
        display.print(F("Pin: 100% (5300mAh)"));
        display.setCursor(14, 44);
        display.print(F("Da reset bo dem!"));
    } else { // TOAST_SETTINGS_SAVED
        display.setCursor(18, 14);
        display.print(F("DA LUU CAI DAT!"));
        display.drawFastHLine(14, 26, 100, SSD1306_WHITE);
        display.setCursor(14, 32);
        display.printf("Sang:%d%% | %dK", lighting.getBrightness(), lighting.getCct());
        display.setCursor(14, 44);
        display.printf("Mode: %s", LightingManager::getPreset(lighting.getMode()).name);
    }

    atomic_display_flush(OLED_SCREEN_SAVED);
}

// Clean minimalist confirmation screen shown briefly (~1.2s) when saving settings from Menu
// Pure black background (~8% lit pixels — zero white-curtain box) + instant zero-wipe cut!
inline void draw_saved_notice_screen() {
    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextWrap(false);
    display.setTextSize(1);

    // Centered header: "DA LUU CAI DAT" (14 chars * 6px = 84px -> x = (128 - 84)/2 = 22)
    display.setCursor(22, 12);
    display.print(F("DA LUU CAI DAT"));
    display.drawFastHLine(16, 24, 96, SSD1306_WHITE);

    // Saved settings summary
    display.setCursor(16, 33);
    if (lighting.getBrightness() == 0) {
        display.printf("Sang: TAT | %dK", lighting.getCct());
    } else {
        display.printf("Sang:%d%% | %dK", lighting.getBrightness(), lighting.getCct());
    }
    display.setCursor(16, 46);
    display.printf("Che do: %s", LightingManager::getPreset(lighting.getMode()).name);

    atomic_display_flush(OLED_SCREEN_SAVED);
}

// On-Demand Universal 1-QR Screen (0 bytes RAM, 0 CPU QR generation):
// - Always displays universal SmartLamp-AI Wi-Fi QR so 100% of Android & iOS phones auto-connect
//   without mDNS (.local) failures or manual Wi-Fi switching!
// - Captive Portal automatically checks WiFi.status():
//     * Not connected to Home Wi-Fi -> opens /wifi setup page
//     * Already connected to Home Wi-Fi -> jumps straight to / control & live sensors!
inline void draw_wifi_qr_screen() {
    display.clearDisplay();
    display.setTextWrap(false);
    enforce_hardware_shield();

    bool sta_ready = (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0)) || g_home_wifi_ok;
    IPAddress disp_ip = (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0))
                            ? WiFi.localIP()
                            : g_home_wifi_ip;
    const uint8_t* bmp = WIFI_QR_BITMAP;
    uint8_t mods = WIFI_QR_MODULES;
    uint8_t pad = (uint8_t)((64 - (mods << 1)) >> 1); // 3px quiet zone around 29x29 (58x58px)

    // Left 64x64: White Quiet Zone + 2x scaled universal Wi-Fi QR modules from PROGMEM
    display.fillRect(0, 0, 64, 64, SSD1306_WHITE);
    for (uint8_t r = 0; r < mods; r++) {
        uint16_t row_off = (uint16_t)r * WIFI_QR_ROW_BYTES;
        for (uint8_t c = 0; c < mods; c++) {
            uint8_t b = pgm_read_byte(&bmp[row_off + (c >> 3)]);
            if (b & (0x80 >> (c & 7))) {
                display.fillRect(pad + (c << 1), pad + (r << 1), 2, 2, SSD1306_BLACK);
            }
        }
    }

    // Right 64x64: Universal 1-QR Status + Live LAN IP when Home Wi-Fi is connected
    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);
    if (sta_ready) {
        display.setCursor(68, 2);
        display.print(F("WIFI OK"));
        display.drawFastHLine(68, 12, 58, SSD1306_WHITE);

        display.setCursor(68, 16);
        display.print(F("Quet: Xem"));
        display.setCursor(68, 25);
        display.print(F("IP LAN:"));

        display.setCursor(68, 35);
        display.printf("%u.%u.", disp_ip[0], disp_ip[1]);
        display.setCursor(68, 44);
        display.printf("%u.%u", disp_ip[2], disp_ip[3]);
    } else {
        display.setCursor(68, 2);
        display.print(F("SETUP QR"));
        display.drawFastHLine(68, 12, 58, SSD1306_WHITE);

        display.setCursor(68, 17);
        display.print(F("SmartLamp"));
        display.setCursor(68, 26);
        display.print(F("-AI"));

        display.setCursor(68, 38);
        display.print(F("12345678"));
    }

    display.drawFastHLine(68, 53, 58, SSD1306_WHITE);
    display.setCursor(68, 56);
    display.print(F("Click:Exit"));

    atomic_display_flush(OLED_SCREEN_QR);
}

inline void update_oled_display() {
    if (!g_oled_online) {
        static unsigned long s_last_oled_retry = 0;
        if (millis() - s_last_oled_retry >= 1500) {
            s_last_oled_retry = millis();
            if (display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR, false, false) || 
                display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR_ALT, false, false)) {
                g_oled_online = true;
                s_oled_shadow_valid = false;
                s_last_oled_screen = OLED_SCREEN_NONE;
                display.setTextWrap(false);
                Wire.setClock(I2C_CLOCK_SPEED);
                Serial.println("[OLED] SSD1306 Hot-Plug Detected & Initialized!");
            }
        }
        return;
    }

    // On-Demand Wi-Fi Setup QR Screen (Double-Click to open, Single-Click to exit)
    if (lighting.isQrScreenActive()) {
        draw_wifi_qr_screen();
        return;
    }

    // 100% Smooth inline rendering: No curtain-drop popup overlays taking over the screen!
    if (lighting.isMenuActive()) {
        draw_menu_screen();
        return;
    }

    // Brief clean confirmation ("DA LUU CAI DAT") right after saving settings from Menu
    if (lighting.getToastType() == LightingManager::TOAST_SETTINGS_SAVED &&
        millis() < lighting.getShowToastUntil()) {
        draw_saved_notice_screen();
        return;
    }

    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextWrap(false); // Prevent stray overflow characters from jumping rows and corrupting layout
    enforce_hardware_shield();

    // -------------------------------------------------------------
    // Header (y = 0): Evenly spaced across 128px with battery icon tucked next to %
    // -------------------------------------------------------------
    display.setTextSize(1);

    // Prepare dynamic text buffers & exact pixel widths (6px/char, last char 5px visible)
    char br_buf[6];
    if (lighting.getBrightness() == 0) {
        strcpy(br_buf, "OFF");
    } else {
        snprintf(br_buf, sizeof(br_buf), "%d%%", lighting.getBrightness());
    }

    const char* wf_str = (WiFi.status() == WL_CONNECTED) ? "WF" : "--";

    char ms_buf[4];
    snprintf(ms_buf, sizeof(ms_buf), "%c%c",
             g_mic_online ? (g_mic_active_listening ? 'M' : 'm') : '-',
             g_speaker_online ? 'S' : '-');

    char cct_buf[6];
    snprintf(cct_buf, sizeof(cct_buf), "%.1fk", (float)lighting.getCct() / 1000.0f);

    int bat_soc = power.getBatteryPercent();
    bool is_charging = power.isCharging();
    bool is_dc = (!is_charging && power.isDirectDc());
    bool has_pwr_badge = (is_charging || is_dc);

    char pct_buf[6];
    if (power.isLowBattery() && ((millis() / 500) % 2 == 0)) {
        strcpy(pct_buf, "!LOW");
    } else {
        snprintf(pct_buf, sizeof(pct_buf), "%d%%", bat_soc);
    }

    int w1 = (int)strlen(br_buf) * 6 - 1;
    int w2 = 11; // "WF" or "--"
    int w3 = 11; // "MS"
    int w4 = (int)strlen(cct_buf) * 6 - 1;
    int pct_w = (int)strlen(pct_buf) * 6 - 1;
    int src_w = has_pwr_badge ? 7 : 0; // 6px lightning/D + 1px gap to battery body
    int w5 = src_w + 16 + 2 + pct_w;   // [badge] + [15px body + 1px nipple] + 2px gap + [pct]

    int free_px = 128 - (w1 + w2 + w3 + w4 + w5);
    if (free_px < 4) free_px = 4;
    int g = free_px / 4;
    int rem = free_px % 4;

    int x1 = 0;
    int x2 = x1 + w1 + g + (rem > 0 ? 1 : 0);
    int x3 = x2 + w2 + g + (rem > 1 ? 1 : 0);
    int x4 = x3 + w3 + g + (rem > 2 ? 1 : 0);
    int x5 = 128 - w5;

    // 1. Brightness / OFF
    display.setCursor(x1, 0);
    display.print(br_buf);

    // 2. WiFi status badge
    display.setCursor(x2, 0);
    display.print(wf_str);

    // 3. Mic & Speaker indicator badges
    display.setCursor(x3, 0);
    display.print(ms_buf);

    // 4. CCT Color Temperature badge (e.g. 4.0k)
    display.setCursor(x4, 0);
    display.print(cct_buf);

    // 5. Right-aligned Power & Battery cluster: [D/⚡] [||||]+ [XX%] (2px gap to %)
    if (is_charging) {
        draw_lightning_bolt(x5, 0);
    } else if (is_dc) {
        display.setCursor(x5, 0);
        display.print(F("D"));
    }

    int bat_x = x5 + src_w;
    display.drawRect(bat_x, 0, 15, 8, SSD1306_WHITE);
    display.drawFastVLine(bat_x + 15, 2, 4, SSD1306_WHITE); // Battery nipple

    // 0..4 Fill segments inside battery icon
    int num_bars = 0;
    if (bat_soc > 75) num_bars = 4;
    else if (bat_soc > 50) num_bars = 3;
    else if (bat_soc > 25) num_bars = 2;
    else if (bat_soc > 10) num_bars = 1;

    for (int b = 0; b < num_bars; b++) {
        display.fillRect(bat_x + 2 + (b * 3), 2, 2, 4, SSD1306_WHITE);
    }

    // Battery Percentage text tightly adjacent (2px after nipple)
    display.setCursor(bat_x + 18, 0);
    display.print(pct_buf);

    // Header divider line
    display.drawFastHLine(0, 9, 128, SSD1306_WHITE);

    // -------------------------------------------------------------
    // Line 1 (y = 12): Environment (Temp, Hum, Light Lux)
    // -------------------------------------------------------------
    display.setCursor(0, 12);
    if (sensors.isBmeOnline()) {
        if (sensors.isBh1750Online()) {
            float lux = sensors.getLux();
            if (lux >= 1000.0f) {
                display.printf("T:%.0fC H:%.0f%% L:%.1fk", sensors.getTemperature(), sensors.getHumidity(), lux / 1000.0f);
            } else {
                display.printf("T:%.0fC H:%.0f%% L:%.0f", sensors.getTemperature(), sensors.getHumidity(), lux);
            }
        } else {
            display.printf("T:%.1fC H:%.0f%% %dhPa", sensors.getTemperature(), sensors.getHumidity(), (int)sensors.getPressure());
        }
    } else if (sensors.isBh1750Online()) {
        display.printf("Light: %.0f Lux", sensors.getLux());
    } else {
        display.print(F("ENV: SENSORS OFFLINE"));
    }

    // -------------------------------------------------------------
    // Line 2 (y = 23): VL53L0X Distance & Posture
    // -------------------------------------------------------------
    display.setCursor(0, 23);
    if (sensors.isTofOnline()) {
        float d_cm = sensors.getDistanceCm();
        display.printf("Dist:%.0fcm ", d_cm);
        if (d_cm < 25.0f) {
            // Flash warning if posture is too close (<25cm hunching alert)
            if ((millis() / 300) % 2 == 0) {
                display.print(F("[CUI SAT! ]"));
            } else {
                display.print(F("[CANH BAO]"));
            }
        } else if (d_cm <= 65.0f) {
            display.print(F("[CHUAN]"));
        } else if (d_cm <= 100.0f) {
            display.print(F("[NGOI XA]"));
        } else {
            display.print(F("[ROI BAN]"));
        }
    } else {
        display.print(F("Dist: TOF OFFLINE"));
    }

    // -------------------------------------------------------------
    // Line 3 (y = 34): PIR Motion & User Presence
    // -------------------------------------------------------------
    display.setCursor(0, 34);
    display.print(F("PIR: "));
    if (sensors.isMotionDetected()) {
        display.print(F("CHUYEN DONG *"));
    } else if (sensors.isPresence()) {
        display.print(F("DANG NGOI YEN"));
    } else {
        display.print(F("VANG MAT (IDLE)"));
    }

    // -------------------------------------------------------------
    // Line 4 & 5 (y = 45..63): Study Timer & Progress Bar
    // -------------------------------------------------------------
    uint32_t session_sec = sensors.getSessionSeconds();
    uint32_t s_min = session_sec / 60;
    uint32_t s_sec = session_sec % 60;

    display.setCursor(0, 45);
    if (sensors.isPresence()) {
        if (s_min >= 45) {
            display.printf("Hoc:%02um%02us [NGHI!]", s_min, s_sec);
        } else {
            display.printf("Hoc:%02um%02us (Max 45m)", s_min, s_sec);
        }
    } else {
        display.print(F("Hoc: San sang (Cho)"));
    }

    // Progress bar for 45-minute study limit (width 96px, height 7px at y=56)
    int progress_w = constrain((int)((session_sec * 94) / (45 * 60)), 0, 94);
    display.drawRect(0, 56, 96, 7, SSD1306_WHITE);
    if (progress_w > 0) {
        display.fillRect(1, 57, progress_w, 5, SSD1306_WHITE);
    }
    display.setCursor(100, 56);
    display.print(F(" 45'"));

    atomic_display_flush(OLED_SCREEN_MAIN);
}

inline bool init_oled_display() {
    delay(100);
    if (display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR, false, false) || 
        display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR_ALT, false, false)) {
        g_oled_online = true;
        s_oled_shadow_valid = false;
        s_last_oled_screen = OLED_SCREEN_NONE;
        display.setTextWrap(false);
        Wire.setClock(I2C_CLOCK_SPEED);
        enforce_hardware_shield();
        display.clearDisplay();
        atomic_display_flush(OLED_SCREEN_NONE, true);
        delay(20);
        show_boot_screen();
        Serial.println("[OLED] SSD1306 128x64 ONLINE!");
        return true;
    } else {
        Serial.println("[OLED] SSD1306 not found on 0x3C or 0x3D.");
        return false;
    }
}
