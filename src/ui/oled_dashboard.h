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
// HEXA HARDWARE DEFENSE SHIELD (ATOMIC SINGLE-TRANSACTION COMMAND STREAM)
// Pairs double-byte commands (20 02, D3 00, DA 12, A8 3F) without intermediate STOP
// ============================================================================
inline void enforce_hardware_shield() {
    Wire.beginTransmission(OLED_I2C_ADDR);
    Wire.write(0x00);                        // Co = 0, D/C = 0 (Command Stream)
    Wire.write(SSD1306_DISPLAYALLON_RESUME); // 0xA4: Force release from 0xA5 white screen latch
    Wire.write(SSD1306_NORMALDISPLAY);       // 0xA6: Force normal non-inverted display
    Wire.write(SSD1306_DEACTIVATE_SCROLL);   // 0x2E: Force kill continuous scroll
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
    Wire.write(SSD1306_DISPLAYON);           // 0xAF: Ensure Display ON
    Wire.endTransmission();
}

// ============================================================================
// ATOMIC PAGE-ANCHORED DISPLAY FLUSH (REPLACES Adafruit_SSD1306::display())
// Eliminates Adafruit_SSD1306::display()'s split 0x21 [STOP] 0x00 [STOP] 0x7F
// command sequence (where 0x7F triggers SETSTARTLINE=63 vertical jumps!) and
// anchors every single 8px Page (0..7) and 64px half-row independently.
// ============================================================================
inline void atomic_display_flush() {
    uint8_t* buf = display.getBuffer();
    if (!buf) return;

    enforce_hardware_shield();

    for (uint8_t page = 0; page < 8; page++) {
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
    }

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
    atomic_display_flush();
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
    atomic_display_flush();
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

    atomic_display_flush();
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

    atomic_display_flush();
}

// On-Demand Dual Static QR Screen (0 bytes RAM, 0 CPU QR generation):
// - If already connected to Home Wi-Fi: shows static QR for http://smartlamp.local (direct control!)
// - If not connected to Home Wi-Fi: shows static QR for SmartLamp-AI SoftAP (Wi-Fi setup)
inline void draw_wifi_qr_screen() {
    display.clearDisplay();
    display.setTextWrap(false);
    enforce_hardware_shield();

    bool sta_ready = (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0));
    const uint8_t* bmp = sta_ready ? LAN_URL_QR_BITMAP : WIFI_QR_BITMAP;
    uint8_t mods = sta_ready ? LAN_URL_QR_MODULES : WIFI_QR_MODULES;
    uint8_t pad = (uint8_t)((64 - (mods << 1)) >> 1); // 7px for 25x25, 3px for 29x29

    // Left 64x64: White Quiet Zone + 2x scaled static QR modules from PROGMEM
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

    // Right 64x64: Context-aware concise info
    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);
    if (sta_ready) {
        display.setCursor(68, 2);
        display.print(F("WEB LAN"));
        display.drawFastHLine(68, 12, 58, SSD1306_WHITE);

        display.setCursor(68, 16);
        display.print(F("smartlamp"));
        display.setCursor(68, 25);
        display.print(F(".local"));

        IPAddress ip = WiFi.localIP();
        display.setCursor(68, 37);
        display.printf("%u.%u.", ip[0], ip[1]);
        display.setCursor(68, 45);
        display.printf("%u.%u", ip[2], ip[3]);
    } else {
        display.setCursor(68, 2);
        display.print(F("WIFI QR"));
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

    atomic_display_flush();
}

inline void update_oled_display() {
    if (!g_oled_online) {
        static unsigned long s_last_oled_retry = 0;
        if (millis() - s_last_oled_retry >= 1500) {
            s_last_oled_retry = millis();
            if (display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR, false, false) || 
                display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR_ALT, false, false)) {
                g_oled_online = true;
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
    display.printf("%2um", min((uint32_t)45, s_min));

    atomic_display_flush();
}

inline bool init_oled_display() {
    delay(100);
    if (display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR, false, false) || 
        display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR_ALT, false, false)) {
        g_oled_online = true;
        display.setTextWrap(false);
        Wire.setClock(I2C_CLOCK_SPEED);
        enforce_hardware_shield();
        display.clearDisplay();
        atomic_display_flush();
        delay(20);
        show_boot_screen();
        Serial.println("[OLED] SSD1306 128x64 ONLINE!");
        return true;
    } else {
        Serial.println("[OLED] SSD1306 not found on 0x3C or 0x3D.");
        return false;
    }
}
