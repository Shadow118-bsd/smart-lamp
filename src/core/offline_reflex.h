#pragma once

#include <Arduino.h>
#include <WiFi.h>
#include "../sensors_manager.h"
#include "../lighting_manager.h"
#include "../audio/audio_subsystem.h"

/*
 * ======================================================================================
 *   SMART DESK LAMP — EDGE-FIRST OFFLINE REFLEX ENGINE (MODULE 2 - FEATURE 2)
 *   Executes deterministic, low-latency C++ reflex behaviors on the ESP32-S3
 *   when local Wi-Fi or PC server is disconnected / powered off:
 *     1. Posture Alert (<25cm hunching for >3s) -> Local audio alert & OLED warning
 *     2. 45-Min Study Overdue Alert -> Local triple-chime rest alert
 *     3. Adaptive Dark Arrival -> Auto-turns on light if room is dark (<50 Lux)
 *     4. Zero-freeze fallback -> All physical buttons and sensors operate 100% locally
 * ======================================================================================
 */

extern SensorsManager sensors;
extern LightingManager lighting;

class OfflineReflexEngine {
public:
    OfflineReflexEngine()
        : m_is_offline(false),
          m_dnd_active(false),
          m_last_hunch_alert_ms(0),
          m_hunch_start_ms(0),
          m_last_overdue_alert_ms(0),
          m_prev_presence(false),
          m_absent_since_ms(0),
          m_last_server_heartbeat_ms(0),
          m_wifi_ever_connected(false),
          m_wifi_down_since_ms(0),
          m_wifi_err_announced(false) {}

    void begin() {
        unsigned long now = millis();
        m_last_server_heartbeat_ms = now;
        m_prev_presence = sensors.isPresence();
        m_wifi_ever_connected = (WiFi.status() == WL_CONNECTED);
        m_wifi_down_since_ms = m_wifi_ever_connected ? 0 : now;
        m_wifi_err_announced = false;
        Serial.println(F("[OFFLINE_REFLEX] Edge-first Reflex Engine ONLINE!"));
    }

    void recordServerHeartbeat() {
        m_last_server_heartbeat_ms = millis();
        m_is_offline = false;
    }

    bool isOffline() const {
        return m_is_offline;
    }

    void setDndMode(bool enabled) {
        m_dnd_active = enabled;
        Serial.printf("[OFFLINE_REFLEX] Focus DND mode: %s\n", enabled ? "ON" : "OFF");
    }

    bool isDndMode() const {
        return m_dnd_active;
    }

    bool isWifiErrorAnnounced() const {
        return m_wifi_err_announced;
    }

    void update(bool suppress_wifi_alert = false) {
        unsigned long now = millis();

        // 1. Evaluate Network Health: Offline if Wi-Fi down or no server packet for > 8s
        bool wifi_down = (WiFi.status() != WL_CONNECTED);
        bool server_silent = (now - m_last_server_heartbeat_ms > 8000);
        m_is_offline = (wifi_down || server_silent);

        // 1b. REFLEX #4: Alexa-Style Offline Wi-Fi Disconnect Voice Alert ("Loi ket noi Wi-Fi" x2)
        //     - Dropped after connected: debounce 5s -> announce 2x ONCE until Wi-Fi recovers
        //     - Booted without Wi-Fi:    debounce 10s -> announce 2x ONCE until Wi-Fi recovers
        //     - Suppressed while user is actively scanning QR or switching Wi-Fi on /wifi
        updateWifiDisconnectAlert(now, wifi_down, suppress_wifi_alert);

        // 2. REFLEX #1: Ergonomic Posture Hunching Alert (<25cm for >3 seconds)
        //    Only chime locally when PC Server is offline (when Online, PC ProactiveCompanionEngine speaks cleanly)
        //    and respect Focus/DND mode.
        if (!m_dnd_active && m_is_offline && sensors.isTofOnline() && sensors.isPresence()) {
            float dist = sensors.getDistanceCm();
            if (dist < 25.0f && dist >= 1.0f) {
                if (m_hunch_start_ms == 0) {
                    m_hunch_start_ms = now;
                } else if (now - m_hunch_start_ms >= 3000) {
                    // Continuous hunching for > 3 seconds: Alert locally every 10 seconds
                    if (m_last_hunch_alert_ms == 0 || now - m_last_hunch_alert_ms >= 10000) {
                        m_last_hunch_alert_ms = now;
                        triggerHunchAlert();
                    }
                }
            } else {
                m_hunch_start_ms = 0;
            }
        } else {
            m_hunch_start_ms = 0;
        }

        // 3. REFLEX #2: Ergonomic Study Overdue Alert (>45 minutes cumulative study)
        //    Only chime locally when PC Server is offline & DND is off (avoids speaker collision with PC voice prompt)
        if (!m_dnd_active && m_is_offline && sensors.isPresence() && sensors.isOverdue()) {
            if (m_last_overdue_alert_ms == 0 || now - m_last_overdue_alert_ms >= 120000) { // Remind every 2 minutes
                m_last_overdue_alert_ms = now;
                triggerOverdueAlert();
            }
        }

        // 4. REFLEX #3: Adaptive Dark Arrival (Auto ON only after genuine >=60s absence in dark room < 50 Lux)
        // Requiring >=60s absence prevents brief 4s ToF dropouts/leaning back from turning lamp back ON right after user turned it OFF!
        bool curr_presence = sensors.isPresence();
        if (!curr_presence) {
            if (m_absent_since_ms == 0) {
                m_absent_since_ms = now;
            }
        } else {
            if (!m_prev_presence && m_absent_since_ms > 0 && (now - m_absent_since_ms >= 60000)) {
                // User genuinely arrived back at desk after >= 60s absence!
                float ambient_lux = sensors.getLux();
                if (ambient_lux < 50.0f && lighting.getBrightness() == 0) {
                    // Room is dark and lamp is currently OFF -> Auto Turn ON to Study Mode (80%, 4000K)
                    Serial.printf("[OFFLINE_REFLEX] Dark room arrival (%.1f Lux, absent %lus) -> Auto turn ON lamp!\n",
                                  ambient_lux, (now - m_absent_since_ms) / 1000UL);
                    lighting.setLampState(1, 80, 4000, 0, false); // Dynamic reflex: don't commit flash & don't obscure OLED
                    // Keep arrival chime low-current (<=0.08) + shield OLED to prevent 3.3V rail sag when LED turns ON simultaneously
                    play_tone(1046.5f, 80, 0.08f);
                    enforce_hardware_shield();
                }
            }
            m_absent_since_ms = 0;
        }
        m_prev_presence = curr_presence;
    }

private:
    void triggerHunchAlert() {
        Serial.println(F("[OFFLINE_REFLEX] Posture Alert: User sitting too close (<25cm) -> Playing local chime!"));
        // Single unbroken I2S session across both notes (zero 'tach tach' start/stop clicks!)
        // Ultra-low-current gentle alert (0.06..0.08 on 12dB 3W amp) prevents 3.3V breadboard sag & OLED glitch
        if (speaker_acquire()) {
            play_tone(880.0f, 50, 0.06f);
            speaker_write_silence_ms(25);
            play_tone(698.46f, 65, 0.08f);
            speaker_release(140, 250);
        }
        enforce_hardware_shield(); // Re-anchor OLED registers immediately after speaker transient
    }

    void triggerOverdueAlert() {
        Serial.println(F("[OFFLINE_REFLEX] Overdue Alert: 45m study limit reached -> Playing rest chime!"));
        // Single unbroken I2S session for 3-note rest melody: E5 (659Hz) -> G5 (784Hz) -> C6 (1046Hz)
        if (speaker_acquire()) {
            play_tone(659.25f, 120, 0.12f);
            speaker_write_silence_ms(30);
            play_tone(783.99f, 120, 0.12f);
            speaker_write_silence_ms(30);
            play_tone(1046.50f, 200, 0.15f);
            speaker_release(140, 300);
        }
        enforce_hardware_shield();
    }

    void updateWifiDisconnectAlert(unsigned long now, bool wifi_down, bool suppress_alert) {
        if (suppress_alert) {
            m_wifi_down_since_ms = 0;
            return;
        }

        if (!wifi_down) {
            m_wifi_ever_connected = true;
            m_wifi_down_since_ms = 0;
            if (m_wifi_err_announced) {
                m_wifi_err_announced = false;
                Serial.println(F("[OFFLINE_REFLEX] Wi-Fi reconnected! Resetting offline voice alert."));
                play_tone(880.0f, 60, 0.08f);
                enforce_hardware_shield();
            }
            return;
        }

        if (m_wifi_down_since_ms == 0) {
            m_wifi_down_since_ms = now;
        }

        unsigned long debounce_ms = m_wifi_ever_connected ? 5000UL : 10000UL;
        if (!m_wifi_err_announced && (now - m_wifi_down_since_ms >= debounce_ms)) {
            m_wifi_err_announced = true;
            Serial.printf("[OFFLINE_REFLEX] Wi-Fi lost for %lus -> Playing 'Loi ket noi Wi-Fi' x2!\n",
                          (now - m_wifi_down_since_ms) / 1000UL);
            play_wifi_error_voice(2);
        }
    }

    bool m_is_offline;
    bool m_dnd_active;
    unsigned long m_last_hunch_alert_ms;
    unsigned long m_hunch_start_ms;
    unsigned long m_last_overdue_alert_ms;
    bool m_prev_presence;
    unsigned long m_absent_since_ms;
    unsigned long m_last_server_heartbeat_ms;
    bool m_wifi_ever_connected;
    unsigned long m_wifi_down_since_ms;
    bool m_wifi_err_announced;
};

// Global extern instance
extern OfflineReflexEngine offline_reflex;
