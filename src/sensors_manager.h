#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME280.h>
#include <VL53L0X.h>
#include <WiFi.h>
#include <WiFiUdp.h>

/* ======================================================================================
 * [LOCKED HARDWARE MODULE] SENSORS CONTROLLER - DO NOT EDIT WITHOUT USER CONFIRMATION
 * ======================================================================================
 * Verified & Calibrated Sensor Subsystem for Smart Desk Lamp (HCI Project):
 *  - VL53L0X Time-of-Flight Laser Sensor (I2C Addr 0x29)
 *  - BME280 Environmental Sensor (I2C Addr 0x76 / 0x77)
 *  - PIR Motion Sensor (Digital Input GPIO 7)
 *  - Shared I2C Bus: SDA = GPIO 8, SCL = GPIO 9 (100kHz standard speed)
 *
 * Calibrated Hysteresis:
 *  - Blind zone (<3.5cm) -> clamped to 1.0cm [CUI SAT!]
 *  - Momentary laser dropouts (<60cm) -> held for 20 frames (1.2s)
 *  - Empty desk (>1.2s) -> gently settles to 120.0cm [ROI BAN]
 * ====================================================================================== */

class SensorsManager {
public:
    static const uint8_t PIN_I2C_SDA = 8;
    static const uint8_t PIN_I2C_SCL = 9;
    static const uint8_t PIN_PIR_OUT = 7;

    SensorsManager()
        : m_wire(&Wire),
          m_bme_online(false),
          m_tof_online(false),
          m_bh1750_online(false),
          m_bh1750_addr(0x23),
          m_lux(300.0f),
          m_temperature(27.5f),
          m_humidity(60.0f),
          m_pressure(1013.2f),
          m_distance_cm(45.0f),
          m_raw_distance_cm(45.0f),
          m_motion_detected(false),
          m_presence(false),
          m_consecutive_8190(0),
          m_consecutive_close(0),
          m_consecutive_valid(0),
          m_consecutive_tof_timeouts(0),
          m_tof_med_idx(0),
          m_tof_med_filled(false),
          m_tof_next_retry_ms(0),
          m_last_tof_ready_ms(0),
          m_empty_desk_start_ms(0),
          m_session_start_ms(0),
          m_last_motion_ms(0),
          m_last_presence_confirm_ms(0),
          m_last_fast_poll_ms(0),
          m_last_slow_poll_ms(0),
          m_last_telemetry_ms(0),
          m_last_tof_debug_ms(0)
    {
        memset(m_telemetry_json, 0, sizeof(m_telemetry_json));
        m_tof_med[0] = m_tof_med[1] = m_tof_med[2] = 45.0f;
    }

    void begin(TwoWire* wire = &Wire) {
        m_wire = wire;

        // 1. Initialize PIR Motion Sensor
        pinMode(PIN_PIR_OUT, INPUT);

        // 2. Initialize BME280 / BMP280
        if (m_bme.begin(0x76, m_wire) || m_bme.begin(0x77, m_wire)) {
            m_bme_online = true;
            m_bme.setSampling(Adafruit_BME280::MODE_NORMAL,
                             Adafruit_BME280::SAMPLING_X1,
                             Adafruit_BME280::SAMPLING_X1,
                             Adafruit_BME280::SAMPLING_X1,
                             Adafruit_BME280::FILTER_X2);
            Serial.println(F("[BME280] ONLINE (0x76/0x77)"));
        } else {
            Serial.println(F("[BME280] Not detected on 0x76/0x77."));
        }

        // 3. Initialize VL53L0X Distance Sensor (Fast 20Hz Non-Blocking Standard Desk Profile 3.5cm - 120cm)
        m_tof.setBus(m_wire);
        m_tof.setTimeout(500); // 500ms during init() so SPAD/VHV/Phase calibration never times out on 100kHz I2C
        if (m_tof.init()) {
            m_tof_online = true;
            m_tof.setTimeout(150);
            // Factory 0.25 MCPS signal limit + 50ms Standard Desk Profile (zero phantom noise jumps & zero <20cm saturation)
            // Back-to-back continuous mode (0) delivers ~20 FPS (~50ms fast response) with ZERO I2C busy-wait!
            m_tof.setSignalRateLimit(0.25f);
            m_tof.setMeasurementTimingBudget(50000);
            m_tof.startContinuous(0);
            m_last_tof_ready_ms = millis();
            Serial.println(F("[VL53L0X] ONLINE Fast 20Hz Non-Blocking Desk Profile (0x29, 50ms, 0.25 MCPS, HW Status Gate)"));
        } else {
            m_tof.setTimeout(150);
            Serial.println(F("[VL53L0X] Not detected on 0x29."));
        }

        // 4. Initialize BH1750 Ambient Light Sensor (I2C 0x23 / 0x5C)
        m_bh1750_online = false;
        m_wire->beginTransmission(0x23);
        if (m_wire->endTransmission() == 0) {
            m_bh1750_online = true;
            m_bh1750_addr = 0x23;
        } else {
            m_wire->beginTransmission(0x5C);
            if (m_wire->endTransmission() == 0) {
                m_bh1750_online = true;
                m_bh1750_addr = 0x5C;
            }
        }
        if (m_bh1750_online) {
            m_wire->beginTransmission(m_bh1750_addr);
            m_wire->write(0x10); // Continuous H-Resolution mode (1 lx resolution)
            m_wire->endTransmission();
            Serial.printf("[BH1750] ONLINE (0x%02X)\n", m_bh1750_addr);
        } else {
            Serial.println(F("[BH1750] Not detected on 0x23 or 0x5C."));
        }

        m_session_start_ms = millis();
        m_last_presence_confirm_ms = millis();
    }

    void update() {
        unsigned long now = millis();

        // Fast Non-Blocking Polling (Every 30ms) -> PIR + 25Hz VL53L0X Data-Ready Read (ZERO blocking I2C spin!)
        if (now - m_last_fast_poll_ms >= 30) {
            m_last_fast_poll_ms = now;

            // --- 1. PIR Motion Sensor Read ---
            bool motion = (digitalRead(PIN_PIR_OUT) == HIGH);
            m_motion_detected = motion;
            if (motion) {
                m_last_motion_ms = now;
            }

            // --- VL53L0X Laser Distance: 25Hz Non-Blocking Data-Ready + 3-Point Median + Fast Hysteresis ---
            if (m_tof_online && (m_tof_next_retry_ms == 0 || now >= m_tof_next_retry_ms)) {
                if (m_tof_next_retry_ms != 0) {
                    // Backoff window expired -> attempt full re-init with 500ms calibration timeout
                    m_tof_next_retry_ms = 0;
                    if (recoverTofStage2()) {
                        m_consecutive_tof_timeouts = 0;
                        m_last_tof_ready_ms = now;
                        Serial.println(F("[VL53L0X] Backoff Recovery: Full re-init SUCCESS!"));
                    } else {
                        m_tof_next_retry_ms = now + 5000;
                        Serial.println(F("[VL53L0X] Backoff Recovery: Still offline, next retry in 5s."));
                    }
                } else {
                    // Non-blocking check of RESULT_INTERRUPT_STATUS (0x13): takes ~0.2ms on I2C, never stalls loop/OLED!
                    uint8_t int_status = m_tof.readReg(0x13);
                    if ((int_status & 0x07) == 0) {
                        // Frame still integrating (~40ms); only treat as stall if silent > 220ms
                        if (now - m_last_tof_ready_ms >= 220) {
                            m_last_tof_ready_ms = now;
                            m_consecutive_tof_timeouts++;
                            if (m_consecutive_tof_timeouts == 2) {
                                // Stage 1 Recovery (~0.44s): Clear stuck interrupt flag (0x0B) & restart back-to-back continuous
                                m_tof.writeReg(0x0B, 0x01);
                                m_tof.stopContinuous();
                                delay(5);
                                m_tof.startContinuous(0);
                                Serial.println(F("[VL53L0X] Recovery Stage 1: Cleared interrupt & restarted 25Hz continuous mode."));
                            } else if (m_consecutive_tof_timeouts >= 4) {
                                // Stage 2 Recovery (~0.88s): Full re-init with 500ms calibration timeout
                                if (recoverTofStage2()) {
                                    m_last_tof_ready_ms = now;
                                    Serial.println(F("[VL53L0X] Recovery Stage 2: Full re-init SUCCESS!"));
                                } else {
                                    m_tof_next_retry_ms = now + 5000;
                                    if (m_distance_cm < 25.0f) {
                                        m_distance_cm = 60.0f;
                                        m_raw_distance_cm = 60.0f;
                                    }
                                    Serial.println(F("[VL53L0X] Recovery Stage 2: Re-init failed -> 5s I2C backoff (OLED protected)."));
                                }
                                m_consecutive_tof_timeouts = 0;
                            }
                        }
                    } else {
                        // Fresh laser frame is READY -> burst-read 12 bytes from RESULT_RANGE_STATUS (0x14..0x1F)
                        // Gives hardware DeviceRangeStatus (buf[0]), AmbientRate (buf[6..7]), SignalRate (buf[8..9]), RangeMM (buf[10..11])
                        uint8_t raw_buf[12] = {0};
                        m_tof.readMulti(0x14, raw_buf, 12);
                        bool i2c_ok = (m_tof.last_status == 0);
                        m_tof.writeReg(0x0B, 0x01); // Clear interrupt immediately so next 50ms frame starts cleanly
                        m_last_tof_ready_ms = now;
                        m_consecutive_tof_timeouts = 0;

                        if (i2c_ok) {
                            uint8_t range_status = (raw_buf[0] & 0x78) >> 3;
                            uint16_t amb_raw = ((uint16_t)raw_buf[6] << 8) | raw_buf[7];
                            uint16_t sig_raw = ((uint16_t)raw_buf[8] << 8) | raw_buf[9];
                            uint16_t dist_mm = ((uint16_t)raw_buf[10] << 8) | raw_buf[11];

                            // VL53L0X hardware DeviceRangeStatusInternal:
                            //   11 = Range Valid (ONLY true coherent measurement!)
                            //   8, 10 = Min Range Fail (object touching / <3cm)
                            //   4 = Signal Fail, 6/9 = Phase Fail, 1..3 = Hardware/Sigma Fail
                            bool hw_valid = (range_status == 11);
                            bool hw_min_range = (range_status == 8 || range_status == 10);

                            if (dist_mm == 65535) {
                                // Stray I2C spike -> ignore cleanly
                            } else if ((hw_valid && (dist_mm == 0 || dist_mm < 35)) || (hw_min_range && dist_mm < 50)) {
                                // Debounce close touch (2 frames @ 20Hz = ~100ms instant touch, zero stray 1.0cm spikes)
                                m_consecutive_8190 = 0;
                                m_consecutive_valid = 0;
                                if (m_consecutive_close < 255) m_consecutive_close++;
                                if (m_consecutive_close >= 2) {
                                    m_raw_distance_cm = 1.0f;
                                    m_distance_cm = 1.0f;
                                    m_tof_med[0] = m_tof_med[1] = m_tof_med[2] = 1.0f;
                                    m_tof_med_filled = true;
                                }
                            } else if (!hw_valid || dist_mm >= 1250) {
                                // Hardware-rejected frame (Phase/Signal/Sigma fail) OR out-of-range (>1.25m)
                                m_consecutive_close = 0;
                                m_consecutive_valid = 0;
                                if (m_consecutive_8190 < 255) m_consecutive_8190++;

                                // Fast ~0.40s hold (8 frames @ 20Hz): absorbs brief dropouts while reacting promptly (<0.5s) on real departure!
                                if (m_consecutive_8190 < 8) {
                                    // Hold previous valid distance cleanly
                                } else {
                                    // Sustained empty desk (>= 0.40s): promptly ramp to 120.0cm [ROI BAN]
                                    m_raw_distance_cm = 120.0f;
                                    m_distance_cm = (0.45f * 120.0f) + (0.55f * m_distance_cm);
                                }
                            } else {
                                // Hardware-verified valid range (status == 11, 35mm..1249mm)
                                m_consecutive_close = 0;
                                if (m_consecutive_valid < 255) m_consecutive_valid++;
                                float sample_cm = dist_mm / 10.0f;

                                // Anti-phantom re-acquire gate: when recovering from sustained empty-desk dropout (m_consecutive_8190 >= 8),
                                // require 2 consecutive hardware-valid frames (~100ms) so 1 stray photon can NEVER cause a jump!
                                if (m_consecutive_8190 >= 8 && m_consecutive_valid < 2) {
                                    m_raw_distance_cm = sample_cm;
                                    m_tof_med[0] = m_tof_med[1] = m_tof_med[2] = sample_cm;
                                    m_tof_med_idx = 0;
                                    m_tof_med_filled = true;
                                } else {
                                    bool fresh_reacquire = (m_consecutive_8190 >= 8);
                                    m_consecutive_8190 = 0;
                                    m_raw_distance_cm = sample_cm;

                                    if (fresh_reacquire) {
                                        // Instant snap to verified target (no sluggish crawl down from 120cm!)
                                        m_tof_med[0] = m_tof_med[1] = m_tof_med[2] = sample_cm;
                                        m_tof_med_idx = 0;
                                        m_tof_med_filled = true;
                                        m_distance_cm = sample_cm;
                                    } else {
                                        m_tof_med[m_tof_med_idx] = sample_cm;
                                        m_tof_med_idx = (m_tof_med_idx + 1) % 3;
                                        float filtered_cm = sample_cm;
                                        if (m_tof_med_filled) {
                                            float a = m_tof_med[0], b = m_tof_med[1], c = m_tof_med[2];
                                            if ((a <= b && b <= c) || (c <= b && b <= a)) filtered_cm = b;
                                            else if ((b <= a && a <= c) || (c <= a && a <= b)) filtered_cm = a;
                                            else filtered_cm = c;
                                        } else if (m_tof_med_idx == 0) {
                                            m_tof_med_filled = true;
                                        }
                                        // Snappy 75/25 blend -> converges in 1-2 frames (50-100ms!)
                                        m_distance_cm = (0.75f * filtered_cm) + (0.25f * m_distance_cm);
                                    }
                                }
                            }

                            if (now - m_last_tof_debug_ms >= 300) {
                                m_last_tof_debug_ms = now;
                                Serial.printf("[TOF_DEBUG] raw_mm=%u, st=%u, sig=%.2f, amb=%.2f, s_8190=%u, cm=%.1f\n",
                                              dist_mm, range_status, sig_raw / 128.0f, amb_raw / 128.0f,
                                              m_consecutive_8190, m_distance_cm);
                            }
                        }
                    }
                }
            }

            // --- 3. SENSOR FUSION: Tightened Presence Detection (PIR + ToF) ---
            bool tof_in_sitting_zone = (m_tof_online && m_distance_cm <= 80.0f);
            bool tof_empty_desk = (m_tof_online && m_distance_cm > 85.0f);

            if (!m_presence) {
                // Condition to ENTER presence: User arrived at desk
                // Requires PIR motion AND ToF confirmed in sitting range (<80cm)
                // (If ToF is offline, fallback to PIR motion)
                if (m_motion_detected && (tof_in_sitting_zone || !m_tof_online)) {
                    m_presence = true;
                    m_session_start_ms = now;
                    m_last_presence_confirm_ms = now;
                    m_empty_desk_start_ms = 0;
                    Serial.println(F("[PRESENCE] USER ARRIVED: PIR motion + ToF in sitting zone!"));
                }
            } else {
                // User is currently PRESENT. Evaluate maintenance vs departure:
                if (tof_empty_desk) {
                    // ToF reads empty (>85cm). Protect study timer from false 4s resets while PIR still sees active user motion!
                    //  - If PIR is quiet (>=5s no motion): confirm real departure in 5 seconds.
                    //  - If PIR is actively moving: hold study session up to 25 seconds (protects against leaning back / ToF dropout).
                    if (m_empty_desk_start_ms == 0) {
                        m_empty_desk_start_ms = now;
                    } else {
                        bool pir_quiet = (!m_motion_detected && (now - m_last_motion_ms >= 5000));
                        unsigned long empty_timeout_ms = pir_quiet ? 5000UL : 25000UL;
                        if (now - m_empty_desk_start_ms >= empty_timeout_ms) {
                            m_presence = false;
                            m_empty_desk_start_ms = 0;
                            Serial.printf("[PRESENCE] DEPARTURE: Desk empty (>85cm) for %lus (pir_quiet=%d).\n",
                                          empty_timeout_ms / 1000UL, pir_quiet ? 1 : 0);
                        }
                    }
                } else {
                    // User is at desk (ToF <= 85cm, or ToF offline)
                    m_empty_desk_start_ms = 0;

                    if (m_motion_detected) {
                        // Active movement at desk
                        m_last_presence_confirm_ms = now;
                    } else if (tof_in_sitting_zone) {
                        // User sitting quietly studying/reading without moving
                        // Guard against static obstacle: if zero PIR motion for > 3 minutes, release
                        if (now - m_last_motion_ms < 180000) {
                            m_last_presence_confirm_ms = now;
                        }
                    }

                    // Fallback departure timeout (20s if ToF offline, or 3m if static object)
                    unsigned long timeout_limit = (!m_tof_online) ? 20000 : 180000;
                    if (now - m_last_presence_confirm_ms > timeout_limit) {
                        m_presence = false;
                        Serial.println(F("[PRESENCE] DEPARTURE TIMEOUT: Presence released."));
                    }
                }
            }
        }

        // Slow Polling (Every 1000ms) -> BME280 Environment & BH1750 Ambient Light
        if (now - m_last_slow_poll_ms >= 1000) {
            m_last_slow_poll_ms = now;
            if (m_bme_online) {
                float t = m_bme.readTemperature();
                float h = m_bme.readHumidity();
                float p = m_bme.readPressure() / 100.0f;
                if (!isnan(t) && t > -30.0f && t < 70.0f) m_temperature = t;
                if (!isnan(h) && h >= 0.0f && h <= 100.0f) m_humidity = h;
                if (!isnan(p) && p > 400.0f && p < 1150.0f) m_pressure = p;
            }
            if (m_bh1750_online) {
                if (m_wire->requestFrom((int)m_bh1750_addr, 2) == 2) {
                    uint16_t raw = ((uint16_t)m_wire->read() << 8) | m_wire->read();
                    m_lux = (float)raw / 1.2f;
                }
            }
        }
    }

    void broadcastTelemetry(WiFiUDP* udp = nullptr, IPAddress broadcastIp = IPAddress(255,255,255,255), uint16_t port = 12346, bool speakerOnline = true, bool oledOnline = true, bool micOnline = true, bool micActive = false, int micPeak = 0) {
        unsigned long now = millis();
        // High-Speed Telemetry: Broadcast every 60ms to synchronize web dashboard in real-time
        if (now - m_last_telemetry_ms < 60) return;
        m_last_telemetry_ms = now;

        uint32_t session_sec = m_presence ? (now - m_session_start_ms) / 1000 : 0;
        bool is_overdue = (session_sec >= 45 * 60);

        snprintf(m_telemetry_json, sizeof(m_telemetry_json),
            "{\"type\":\"SENSOR_TELEMETRY\","
            "\"bme280\":{\"temp_c\":%.1f,\"humidity_pct\":%.1f,\"pressure_hpa\":%.1f,\"hardware_online\":%s},"
            "\"bh1750\":{\"lux\":%.1f,\"hardware_online\":%s},"
            "\"vl53l0x\":{\"distance_cm\":%.1f,\"is_user_near\":%s,\"hardware_online\":%s},"
            "\"pir\":{\"motion\":%s,\"presence\":%s,\"session_sec\":%u,\"is_overdue\":%s},"
            "\"speaker\":{\"status\":\"%s\",\"pin_bclk\":10,\"pin_lrc\":11,\"pin_din\":12},"
            "\"oled\":{\"status\":\"%s\"},"
            "\"mic\":{\"status\":\"%s\",\"active_listening\":%s,\"peak\":%d,\"pin_ws\":5,\"pin_sck\":4,\"pin_sd\":6}}",
            m_temperature, m_humidity, m_pressure, m_bme_online ? "true" : "false",
            m_lux, m_bh1750_online ? "true" : "false",
            m_distance_cm, (m_distance_cm < 60.0f) ? "true" : "false", m_tof_online ? "true" : "false",
            m_motion_detected ? "true" : "false", m_presence ? "true" : "false",
            session_sec, is_overdue ? "true" : "false",
            speakerOnline ? "ONLINE" : "OFFLINE",
            oledOnline ? "ONLINE" : "OFFLINE",
            micOnline ? "ONLINE" : "OFFLINE",
            micActive ? "true" : "false",
            micPeak
        );

        Serial.print(F("[TELEMETRY] "));
        Serial.println(m_telemetry_json);

        if (udp && WiFi.status() == WL_CONNECTED) {
            udp->beginPacket(broadcastIp, port);
            udp->write((const uint8_t*)m_telemetry_json, strlen(m_telemetry_json));
            udp->endPacket();
        }
    }

    // Public Getters
    float getDistanceCm() const { return m_distance_cm; }
    float getRawDistanceCm() const { return m_raw_distance_cm; }
    float getTemperature() const { return m_temperature; }
    float getHumidity() const { return m_humidity; }
    float getPressure() const { return m_pressure; }
    float getLux() const { return m_lux; }
    bool isBh1750Online() const { return m_bh1750_online; }
    bool isMotionDetected() const { return m_motion_detected; }
    bool isPresence() const { return m_presence; }
    uint32_t getSessionSeconds() const { return m_presence ? (millis() - m_session_start_ms) / 1000 : 0; }
    bool isOverdue() const { return getSessionSeconds() >= (45 * 60); }
    bool isBmeOnline() const { return m_bme_online; }
    bool isTofOnline() const { return m_tof_online; }
    const char* getTelemetryJson() const { return m_telemetry_json; }

private:
    // Helper: Clean Stage-2 VL53L0X recovery with proper 500ms calibration timeout
    // (150ms timeout was too short for SPAD/VHV/Phase calibration at runtime on 100kHz I2C!)
    bool recoverTofStage2() {
        // Attempt 1: Clean stop + re-init without harsh 0xBF reset
        m_tof.writeReg(0x0B, 0x01);
        m_tof.stopContinuous();
        delay(10);
        m_tof.setTimeout(500);
        if (m_tof.init()) {
            m_tof.setTimeout(150);
            m_tof.setSignalRateLimit(0.25f);
            m_tof.setMeasurementTimingBudget(50000);
            m_tof.startContinuous(0);
            return true;
        }
        // Attempt 2: Soft-reset (0xBF) with proper 20ms boot settle + 500ms init timeout
        m_tof.writeReg(0xBF, 0x00);
        delay(10);
        m_tof.writeReg(0xBF, 0x01);
        delay(20);
        m_tof.setTimeout(500);
        if (m_tof.init()) {
            m_tof.setTimeout(150);
            m_tof.setSignalRateLimit(0.25f);
            m_tof.setMeasurementTimingBudget(50000);
            m_tof.startContinuous(0);
            return true;
        }
        m_tof.setTimeout(150);
        return false;
    }

    TwoWire* m_wire;
    Adafruit_BME280 m_bme;
    VL53L0X m_tof;

    bool m_bme_online;
    bool m_tof_online;
    bool m_bh1750_online;
    uint8_t m_bh1750_addr;

    float m_temperature;
    float m_humidity;
    float m_pressure;
    float m_lux;
    float m_distance_cm;
    float m_raw_distance_cm;
    bool m_motion_detected;
    bool m_presence;

    uint8_t m_consecutive_8190;
    uint8_t m_consecutive_close;
    uint8_t m_consecutive_valid;
    uint8_t m_consecutive_tof_timeouts;
    float m_tof_med[3];
    uint8_t m_tof_med_idx;
    bool m_tof_med_filled;
    unsigned long m_tof_next_retry_ms;
    unsigned long m_last_tof_ready_ms;
    unsigned long m_empty_desk_start_ms;
    unsigned long m_session_start_ms;
    unsigned long m_last_motion_ms;
    unsigned long m_last_presence_confirm_ms;
    unsigned long m_last_fast_poll_ms;
    unsigned long m_last_slow_poll_ms;
    unsigned long m_last_telemetry_ms;
    unsigned long m_last_tof_debug_ms;

    char m_telemetry_json[512];
};
