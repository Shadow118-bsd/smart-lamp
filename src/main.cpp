#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME280.h>
#include <VL53L0X.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Preferences.h>
#include "driver/i2s.h"
#include "esp32-hal-tinyusb.h"

// 🔒 LOCKED SENSORS SUBSYSTEM & CORE MANAGERS (Precedes hardware_pins.h to prevent macro name clash)
#include "sensors_manager.h"
#include "lighting_manager.h"
#include "power_manager.h"

// Clean Architecture Modules
#include "config/hardware_pins.h"
#include "ui/oled_dashboard.h"
#include "audio/audio_subsystem.h"
#include "embedded_web_server.h"
#include "core/offline_reflex.h"
#include "network/lan_discovery.h"

/*
 * ======================================================================================
 *   SMART DESK LAMP — MASTER APPLICATION CONTROLLER (CLEAN ARCHITECTURE)
 *   Subsystems:
 *     - config/hardware_pins.h : Pin assignments & hardware constants
 *     - sensors_manager.h      : [LOCKED] VL53L0X, BME280, PIR, Hysteresis presence engine
 *     - lighting_manager.h     : Dual PWM MOSFET (Warm/Cool), Gamma 2.2, Rotary FSM
 *     - power_manager.h        : INA219, Coulomb Counter, Battery UPS & UVLO
 *     - ui/oled_dashboard.h    : SSD1306 128x64 display, menu, toast, anti-jitter
 *     - audio/audio_subsystem.h: MAX98357A I2S speaker, INMP441 I2S mic, DSP filters
 *     - embedded_web_server.h  : Port 80 HTTP server, REST API, Single Page App
 * ======================================================================================
 */

// OLED Display SSD1306 Concrete Instance (128x64, strictly 100kHz to eliminate bus collision & pixel shift)
Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET, 100000, 100000);
bool g_oled_online = false;

// Audio Subsystem Concrete State Definitions
bool g_speaker_online = false;
bool g_mic_online = false;
volatile bool g_mic_active_listening = false;
volatile bool g_mic_user_muted = false;
volatile bool g_mic_voice_active = false;
volatile bool g_speaker_playing = false;
volatile unsigned long g_mic_mute_until_ms = 0;
volatile int16_t g_mic_last_peak = 0;
volatile uint16_t g_mic_last_mae = 0;
volatile int32_t g_mic_max_l = 0;
volatile int32_t g_mic_max_r = 0;
volatile int g_mic_last_res = -999;
volatile uint32_t g_mic_last_bytes_read = 0;
volatile int32_t g_mic_s0 = 0;
volatile int32_t g_mic_s1 = 0;
volatile int32_t g_mic_max_raw = 0;

// Wi-Fi Config & Verified Home Wi-Fi Snapshot (preserved while SoftAP is isolated on Ch 1 for QR scanning)
const char* WIFI_SSID = "Nemo";
const char* WIFI_PASS = "Nemo@271105";
const IPAddress BROADCAST_IP(255, 255, 255, 255);
bool g_home_wifi_ok = false;
IPAddress g_home_wifi_ip(0, 0, 0, 0);
String g_home_wifi_ssid = "";

WiFiUDP udp;
WiFiUDP udp_audio;
WiFiUDP udp_speaker;
volatile bool g_udp_ready = false;
volatile unsigned long g_udp_backoff_until_ms = 0;
IPAddress g_server_ip(0, 0, 0, 0); // Dynamically bound only when a real PC Server handshakes via LAN Discovery (prevents 1.3s ARP stall!)

// 🔒 LOCKED SENSORS SUBSYSTEM INSTANCE (BME280 + VL53L0X + PIR)
SensorsManager sensors;

// 💡 LIGHTING & ROTARY SUBSYSTEM INSTANCE (MODULE 3)
LightingManager lighting;

// ⚡ POWER MANAGEMENT & INA219 SUBSYSTEM INSTANCE (MODULE 3)
PowerManager power;

// 🧠 EDGE-FIRST OFFLINE REFLEX ENGINE (FEATURE 2)
OfflineReflexEngine offline_reflex;

// 🔍 AUTO LAN DISCOVERY SERVICE (FEATURE 3)
LanDiscoveryService lan_discovery;

// Performance Timers
unsigned long g_last_oled_ms = 0;

void process_control_command(const String& cmd) {
    if (cmd.startsWith("[SET_LAMP:")) {
        int p1 = cmd.indexOf(':');
        int p2 = cmd.indexOf(':', p1 + 1);
        int p3 = cmd.indexOf(':', p2 + 1);
        int p4 = cmd.indexOf(':', p3 + 1);
        int p5 = cmd.indexOf(']', p4 + 1);
        if (p1 > 0 && p2 > 0 && p3 > 0 && p4 > 0 && p5 > 0) {
            int pwr = cmd.substring(p1 + 1, p2).toInt();
            int br  = cmd.substring(p2 + 1, p3).toInt();
            int cct = cmd.substring(p3 + 1, p4).toInt();
            int md  = cmd.substring(p4 + 1, p5).toInt();

            lighting.setLampState(pwr, br, cct, md, true);
        }
    }
}

// 100% Non-blocking Serial Command Parser
void handle_serial_char(char c) {
    static char s_cmd_buf[128];
    static size_t s_cmd_len = 0;

    if (c == '\n' || c == '\r') {
        if (s_cmd_len > 0) {
            s_cmd_buf[s_cmd_len] = '\0';
            String cmd = String(s_cmd_buf);
            cmd.trim();
            offline_reflex.recordServerHeartbeat();
            if (cmd.startsWith("[VOICE_START:")) {
                int idx1 = cmd.indexOf(':');
                int idx2 = cmd.indexOf(':', idx1 + 1);
                int idx3 = cmd.indexOf(']', idx2 + 1);
                if (idx2 > 0 && idx3 > 0) {
                    uint32_t total_bytes = cmd.substring(idx2 + 1, idx3).toInt();
                    if (total_bytes > 0 && total_bytes < 2000000) {
                        stream_audio_from_serial(total_bytes);
                    }
                }
            } else if (cmd.startsWith("[SET_LAMP:")) {
                process_control_command(cmd);
            } else if (cmd == "PLAY_CHIME" || cmd == "TEST_AUDIO") {
                play_startup_chime();
            } else if (cmd == "PLAY_VOICE" || cmd == "TEST_VOICE") {
                play_boot_voice();
            } else if (cmd == "PLAY_WIFI_ERR" || cmd == "TEST_WIFI_ERR") {
                play_wifi_error_voice(2);
            } else if (cmd == "CHECK_MIC") {
                Serial.printf("[MIC_CHECK] res=%d, bytes=%u, peak=%d, max_raw=%ld (L=%ld, R=%ld), s0=%ld, s1=%ld\n",
                              g_mic_last_res, g_mic_last_bytes_read, (int)g_mic_last_peak,
                              (long)g_mic_max_raw, (long)g_mic_max_l, (long)g_mic_max_r,
                              (long)g_mic_s0, (long)g_mic_s1);
            } else if (cmd == "DIAG_MIC") {
                diagnose_mic_hardware();
            } else if (cmd == "[RESET_OLED]" || cmd == "RESET_OLED" || cmd == "REINIT_OLED") {
                init_oled_display();
                Serial.println(F("[OLED] Re-initialized SSD1306 via command."));
            } else if (cmd == "SHOW_QR" || cmd == "[SHOW_QR]") {
                // Only set QR flag here; loop()'s single transition handler runs ensure_clean_softap_dhcp() ONCE
                lighting.setQrScreenActive(true);
                Serial.println(F("[OLED] Wi-Fi QR Screen OPENED via Serial."));
            } else if (cmd == "HIDE_QR" || cmd == "[HIDE_QR]") {
                lighting.setQrScreenActive(false);
                Serial.println(F("[OLED] Wi-Fi QR Screen CLOSED via Serial."));
            } else if (cmd == "WIFI_INFO") {
                Serial.printf("[WIFI_INFO] mode=%d, ap_ssid='%s', ap_ip=%s, ap_sta=%u, ch=%d, txpwr=%d, sta_stat=%d, sta_ip=%s, rssi=%d, rst=%d, heap=%u, max=%u, chipT=%.1fC\n",
                              (int)WiFi.getMode(), WiFi.softAPSSID().c_str(), WiFi.softAPIP().toString().c_str(),
                              WiFi.softAPgetStationNum(), WiFi.channel(), (int)WiFi.getTxPower(),
                              (int)WiFi.status(), WiFi.localIP().toString().c_str(), WiFi.RSSI(),
                              (int)esp_reset_reason(), ESP.getFreeHeap(), ESP.getMaxAllocHeap(), temperatureRead());
            } else if (cmd == "[CAPTURE_OLED]" || cmd == "DUMP_OLED" || cmd == "CAPTURE_OLED") {
                uint8_t* buf = display.getBuffer();
                if (buf) {
                    Serial.println(F("[OLED_FRAME_START:1024]"));
                    Serial.write(buf, 1024);
                    Serial.println(F("\n[OLED_FRAME_END]"));
                    Serial.flush();
                } else {
                    Serial.println(F("[OLED_FRAME_ERROR:NULL_BUFFER]"));
                }
            } else if (cmd == "[ENTER_BOOTLOADER]" || cmd == "BOOTLOADER" || cmd == "[REBOOT_BOOTLOADER]") {
                Serial.println("[SYSTEM] Rebooting...");
                Serial.flush();
                delay(50);
                esp_restart();
            }
            s_cmd_len = 0;
        }
    } else if (s_cmd_len < sizeof(s_cmd_buf) - 1) {
        s_cmd_buf[s_cmd_len++] = c;
    }
}

void setup() {
    setCpuFrequencyMhz(80); // 80MHz keeps full 80MHz APB/Wi-Fi/I2S/PWM clocks while cutting ESP32-S3 SuperMini heat & power!
    Serial.setRxBufferSize(16384); // Expand USB-CDC RX buffer to 16KB to prevent ANY byte loss
    Serial.begin(115200);
    // Power-On Rail Stabilization (750ms lets USB/5V capacitors & MAX98357A settle cleanly on cold plug-in)
    delay(750);

    Serial.println("\n========================================================");
    Serial.println("  💡 SMART DESK LAMP — CLEAN ARCHITECTURE BOOTING ");
    Serial.println("========================================================");

    // 1. Hardware I2C Bus Recovery (9 clock pulses to release any frozen I2C slave like VL53L0X)
    pinMode(PIN_I2C_SDA, INPUT_PULLUP);
    pinMode(PIN_I2C_SCL, OUTPUT);
    digitalWrite(PIN_I2C_SCL, HIGH);
    delayMicroseconds(10);
    for (int i = 0; i < 9; i++) {
        digitalWrite(PIN_I2C_SCL, LOW);
        delayMicroseconds(10);
        digitalWrite(PIN_I2C_SCL, HIGH);
        delayMicroseconds(10);
    }
    // Generate I2C STOP condition
    pinMode(PIN_I2C_SDA, OUTPUT);
    digitalWrite(PIN_I2C_SDA, LOW);
    delayMicroseconds(10);
    digitalWrite(PIN_I2C_SCL, HIGH);
    delayMicroseconds(10);
    digitalWrite(PIN_I2C_SDA, HIGH);
    delayMicroseconds(10);

    // 2. Initialize I2C Bus on SDA=GPIO 8, SCL=GPIO 9 (100kHz Standard Robust I2C)
    Serial.println("[I2C] Initializing Bus on SDA=GPIO 8, SCL=GPIO 9 (100kHz)...");
    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL, I2C_CLOCK_SPEED);
    Wire.setTimeOut(I2C_TIMEOUT_MS);

    // 3. Wake SSD1306 OLED early and HOLD Welcome Screen while peripherals & power rails stabilize
    init_oled_display();
    show_boot_voice_screen(); // Display "SMART DESK LAMP / CHAO BAN!" immediately (no 3s black screen)

    // 4. Initialize Lighting & Rotary Subsystem (keeps LED strip cleanly OFF at 0% during boot)
    lighting.begin(play_tone, []() {
        power.calibrateFull();
    });

    // 5. Initialize MAX98357A Speaker & play boot chime/voice FIRST while Welcome Screen stays up
    //    (Speaker amp finishes & auto-shuts down BEFORE Wi-Fi RF calibration starts -> clean 3.3V rail!)
    init_i2s_speaker();
    play_startup_chime(); // Startup chime
    delay(250);           // Let USB/breadboard power rail & MAX98357A capacitors recharge 100% before voice
    play_boot_voice();    // AI Voice: "Chào bạn, Tôi là trợ lý đèn thông minh"

    // 6. Initialize INMP441 I2S Microphone (WS=GPIO 4, SCK=GPIO 5, SD=GPIO 6 on I2S_NUM_0)
    init_i2s_microphone();

    // 7. Quiet Rail Settling + Re-anchor Welcome Screen cleanly after speaker auto-shutdown
    delay(250);
    show_boot_voice_screen(); // Re-applies enforce_hardware_shield() cleanly

    // 8. Initialize Wi-Fi (AP+STA) & Web Server ON A 100% QUIET POWER RAIL (prevents corrupted RF calibration!)
    Serial.printf("[BOOT] Reset Reason: %d\n", (int)esp_reset_reason());
    WiFi.persistent(false); // Prevent SPI Flash writes / CPU1 Interrupt WDT panics on AP/STA switches
    WiFi.onEvent([](WiFiEvent_t event, WiFiEventInfo_t info) {
        if (event == ARDUINO_EVENT_WIFI_AP_START) {
            Serial.printf("[SOFTAP] AP STARTED: SSID='%s', IP=%s, Ch=%d\n",
                          WiFi.softAPSSID().c_str(), WiFi.softAPIP().toString().c_str(), WiFi.channel());
        } else if (event == ARDUINO_EVENT_WIFI_AP_STACONNECTED) {
            Serial.printf("[SOFTAP] Client CONNECTED (stations=%u)\n", WiFi.softAPgetStationNum());
        } else if (event == ARDUINO_EVENT_WIFI_AP_STAIPASSIGNED) {
            Serial.printf("[SOFTAP] DHCP IP ASSIGNED -> %s\n", IPAddress(info.wifi_ap_staipassigned.ip.addr).toString().c_str());
        } else if (event == ARDUINO_EVENT_WIFI_AP_STADISCONNECTED) {
            Serial.printf("[SOFTAP] Client DISCONNECTED (stations=%u)\n", WiFi.softAPgetStationNum());
        } else if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
            WiFi.setSleep(false);
            esp_wifi_set_ps(WIFI_PS_NONE);
            esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G);
            WiFi.setTxPower(WIFI_POWER_8_5dBm);
        }
    });
    WiFi.mode(WIFI_AP_STA);
    WiFi.setAutoReconnect(false);       // Prevent 4-second 1.13s active-scan power spikes when saved router is out of range
    WiFi.softAPConfig(IPAddress(192, 168, 4, 1), IPAddress(192, 168, 4, 1), IPAddress(255, 255, 255, 0));
    WiFi.softAP("SmartLamp-AI", "12345678", 1, 0, 4);
    delay(150); // Let SoftAP RF settle cleanly before capping TX power
    WiFi.setTxPower(WIFI_POWER_8_5dBm); // Cap RF TX power on ESP32-S3 SuperMini to prevent 3.3V rail droop & I2C/OLED EMI glitches
    esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G); // Robust 11b/g modulation prevents 11n MCS7 stalls on tiny ceramic antenna
    esp_wifi_set_ps(WIFI_PS_NONE);
    WiFi.setSleep(false); // Disable modem sleep to prevent DHCP timeouts & latency

    String active_ssid = WIFI_SSID;
    String active_pass = WIFI_PASS;
    if (load_stored_wifi(active_ssid, active_pass)) {
        Serial.printf("[WIFI] Loaded saved credentials from NVS: SSID '%s'\n", active_ssid.c_str());
    } else {
        Serial.printf("[WIFI] Using default credentials: SSID '%s'\n", active_ssid.c_str());
    }
    WiFi.begin(active_ssid.c_str(), active_pass.c_str());
    Serial.printf("[WIFI] Connecting to '%s'... SoftAP 'SmartLamp-AI' Active at 192.168.4.1 (NVS Mode=%d, CCT=%dK)\n",
                  active_ssid.c_str(), lighting.getMode(), lighting.getCct());

    init_embedded_web_server();
    lan_discovery.begin();

    // 9. 🔒 INITIALIZE SENSORS & INA219 ON QUIET, STABILIZED 100kHz I2C BUS
    sensors.begin(&Wire);
    power.begin(&Wire);

    // 10. Hold Welcome Screen for ~1.8s while sensors warm up & converge to true live values (and Wi-Fi settles)
    Serial.println("[BOOT] Holding welcome screen while sensors & Wi-Fi stabilize (~1.8s)...");
    unsigned long warmup_start = millis();
    while (millis() - warmup_start < 1800) {
        sensors.update();
        power.update();
        handle_embedded_web_server_client();
        delay(60);
    }
    // Final clean shield refresh right before handing off to live telemetry dashboard
    enforce_hardware_shield();

    // 11. Start Microphone Stream Task (Core 1, Priority 1 + 4ms cooperative yield) & Offline Reflex Engine
    xTaskCreatePinnedToCore(mic_stream_task, "mic_stream", 4096, NULL, 1, NULL, 1);
    offline_reflex.begin();
}

void loop() {
    unsigned long now = millis();

    // 🌐 Handle Standalone Embedded Web Server & Captive Portal DNS
    process_captive_portal_dns();
    update_wifi_reconnect_state(); // Keep QR screen open until user presses button once to return Home
    handle_embedded_web_server_client();

    // 🔒 Fast/Slow Sensor Polling & Hysteresis Filtering (Handled by locked module)
    sensors.update();

    // 💡 Update Rotary Knob, Debounce & Dual-Channel PWM (Module 3)
    static bool s_prev_qr_active = false;
    lighting.update();
    if (lighting.isQrScreenActive() && !s_prev_qr_active) {
        // Universal 1-QR Flow:
        // Snapshot Home Wi-Fi & switch to PURE WIFI_AP (Ch 1, HT20, PS_NONE) so phones get DHCP IP immediately!
        ensure_clean_softap_dhcp();
        start_captive_portal_dns();
    } else if (!lighting.isQrScreenActive() && s_prev_qr_active) {
        // User exited QR screen via Single-Click -> Restore AP+STA & reconnect stored Home Wi-Fi cleanly
        stop_captive_portal_dns();
        if (!is_wifi_reconnecting()) {
            if (WiFi.getMode() != WIFI_AP_STA) {
                WiFi.mode(WIFI_AP_STA);
                WiFi.setTxPower(WIFI_POWER_8_5dBm);
                esp_wifi_set_ps(WIFI_PS_NONE);
            }
            if (WiFi.status() != WL_CONNECTED) {
                String saved_ssid = WIFI_SSID;
                String saved_pass = WIFI_PASS;
                load_stored_wifi(saved_ssid, saved_pass);
                WiFi.begin(saved_ssid.c_str(), saved_pass.c_str());
                Serial.printf("[CAPTIVE_PORTAL] Exited QR -> Resuming STA Wi-Fi '%s'...\n", saved_ssid.c_str());
            }
        }
    }
    s_prev_qr_active = lighting.isQrScreenActive();

    // ⚡ Update Power Management, INA219 Sampling & Edge-First Offline Reflex
    power.update();
    offline_reflex.update(lighting.isQrScreenActive() || is_wifi_reconnecting());

    // 🔒 Apply UVLO Protection AFTER offline_reflex so auto-on cannot bypass low-battery cap!
    if (power.getPowerSource() == POWER_SRC_BATTERY && power.isCritical()) {
        lighting.capBrightness(0);
    } else if (power.getPowerSource() == POWER_SRC_BATTERY && power.isLowBattery()) {
        lighting.capBrightness(20);
    }

    // Ensure UDP sockets are cleanly bound once Wi-Fi is connected AND valid IP is assigned by DHCP
    if (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0)) {
        if (!g_udp_ready) {
            udp.stop();
            udp.begin(UDP_TELEMETRY_PORT);
            udp_audio.stop();
            udp_audio.begin(UDP_AUDIO_PORT);
            udp_speaker.stop();
            udp_speaker.begin(UDP_SPEAKER_PORT);
            g_udp_ready = true;
            capture_home_wifi_snapshot();
            MDNS.end();
            if (MDNS.begin("smartlamp")) {
                MDNS.addService("http", "tcp", 80);
            }
            Serial.printf("[WIFI] Connected! IP: %s, Subnet Broadcast: %s | http://smartlamp.local & UDP Ready!\n",
                          WiFi.localIP().toString().c_str(), WiFi.broadcastIP().toString().c_str());
        }
    } else {
        g_udp_ready = false;
    }

    static unsigned long s_last_net_diag_ms = 0;
    if (now - s_last_net_diag_ms >= 2000) {
        s_last_net_diag_ms = now;
        Serial.printf("[LAMP_NET] Ready=%d, WF_Stat=%d, IP=%s, Subnet=%s, Server=%s, Heap=%u, MaxBlk=%u, ChipT=%.1fC\n",
                      g_udp_ready ? 1 : 0, (int)WiFi.status(),
                      WiFi.localIP().toString().c_str(),
                      WiFi.broadcastIP().toString().c_str(),
                      g_server_ip.toString().c_str(),
                      ESP.getFreeHeap(), ESP.getMaxAllocHeap(), temperatureRead());
    }

    // Check UDP Telemetry & Discovery Port (12346) for incoming PC Server Discovery or commands
    if (g_udp_ready) {
        int packet_size = udp.parsePacket();
        if (packet_size > 0) {
            IPAddress sender_ip = udp.remoteIP();
            uint16_t sender_port = udp.remotePort();
            if (sender_ip != IPAddress(0, 0, 0, 0)) {
                g_server_ip = sender_ip;
            }
            char packet_buf[256];
            int len = udp.read(packet_buf, sizeof(packet_buf) - 1);
            if (len > 0) {
                packet_buf[len] = '\0';
                String pkt = String(packet_buf);
                if (lan_discovery.handlePacket(pkt, sender_ip, sender_port)) {
                    offline_reflex.recordServerHeartbeat();
                } else if (pkt.startsWith("[SET_LAMP:")) {
                    process_control_command(pkt);
                    offline_reflex.recordServerHeartbeat();
                }
            }
        }
    }

    // Check UDP Speaker Port (12347) for incoming voice streams or test commands over Wi-Fi
    if (g_udp_ready) {
        int packet_size = udp_speaker.parsePacket();
        if (packet_size > 0) {
            IPAddress sender_ip = udp_speaker.remoteIP();
            if (sender_ip != IPAddress(0, 0, 0, 0)) {
                g_server_ip = sender_ip; // Dynamically bind laptop IP
            }
            offline_reflex.recordServerHeartbeat();
            char packet_buf[512];
            int len = udp_speaker.read(packet_buf, sizeof(packet_buf) - 1);
            if (len > 0) {
                packet_buf[len] = '\0';
                String pkt = String(packet_buf);
                if (pkt.startsWith("[VOICE_PULL:")) {
                    int idx1 = pkt.indexOf(':');
                    int idx2 = pkt.indexOf(':', idx1 + 1);
                    int idx3 = pkt.indexOf(':', idx2 + 1);
                    int idx_end = pkt.indexOf(']', idx2 + 1);
                    if (idx2 > 0 && idx_end > 0) {
                        uint32_t total_bytes = 0;
                        uint32_t tts_id = 0;
                        if (idx3 > 0 && idx3 < idx_end) {
                            total_bytes = pkt.substring(idx2 + 1, idx3).toInt();
                            tts_id = pkt.substring(idx3 + 1, idx_end).toInt();
                        } else {
                            total_bytes = pkt.substring(idx2 + 1, idx_end).toInt();
                        }
                        if (total_bytes > 0 && total_bytes < 2000000) {
                            stream_audio_from_http_tcp(total_bytes, tts_id);
                        }
                    }
                } else if (pkt.startsWith("[VOICE_START:")) {
                    int idx1 = pkt.indexOf(':');
                    int idx2 = pkt.indexOf(':', idx1 + 1);
                    int idx3 = pkt.indexOf(']', idx2 + 1);
                    if (idx2 > 0 && idx3 > 0) {
                        uint32_t total_bytes = pkt.substring(idx2 + 1, idx3).toInt();
                        if (total_bytes > 0 && total_bytes < 2000000) {
                            stream_audio_from_udp(total_bytes);
                        }
                    }
                } else if (pkt.startsWith("[SET_LAMP:")) {
                    process_control_command(pkt);
                } else if (pkt.startsWith("PLAY_CHIME") || pkt.startsWith("TEST_AUDIO")) {
                    play_startup_chime();
                }
            }
        }
    }

    // Check Serial via non-blocking character accumulator
    while (Serial.available()) {
        handle_serial_char((char)Serial.read());
    }

    // Rock-Solid OLED Display Refresh:
    // 100ms when actively rotating knob / in menu (~10 FPS), 300ms in idle (frees I2C 100kHz bus headroom for VL53L0X)
    uint32_t oled_interval = (lighting.isMenuActive() || lighting.needDisplayRefresh()) ? 100 : 300;
    if (now - g_last_oled_ms >= oled_interval) {
        bool user_triggered = lighting.needDisplayRefresh();
        g_last_oled_ms = now;
        lighting.clearDisplayRefresh();
        if (user_triggered && g_oled_online) {
            reengage_oled_charge_pump(); // Instant wake if OLED browned out before user pressed knob
        }
        update_oled_display();
    }

    // Only transmit UDP telemetry when an active PC Server has paired & sent heartbeat (eliminates 1.3s ARP stall!)
    bool pc_server_active = (g_udp_ready && WiFi.status() == WL_CONNECTED &&
                             g_server_ip != IPAddress(0, 0, 0, 0) && !offline_reflex.isOffline());
    bool udp_tx_allowed = pc_server_active && !g_speaker_playing && ((long)(now - g_udp_backoff_until_ms) >= 0);

    // 🧠 Offline On-Device TinyML Voice Recognition:
    //    Active when Wi-Fi is offline OR when on external power (USB Direct DC or Charger Module) without PC Server
    //    (never stacks Wi-Fi + TinyML on pure battery!)
    bool allow_tinyml = !lighting.isQrScreenActive() &&
                        ((WiFi.status() != WL_CONNECTED) || (!pc_server_active && (power.isDirectDc() || power.isCharging())));
    tinyml_try_recognize(allow_tinyml);

    // 🔒 Broadcast Telemetry (every 100ms on Serial, plus UDP every 500ms when PC Server is online & not in ENOMEM backoff)
    static unsigned long s_last_telemetry_call_ms = 0;
    static unsigned long s_last_udp_sensor_ms = 0;
    if (now - s_last_telemetry_call_ms >= 100) {
        s_last_telemetry_call_ms = now;
        bool send_udp_now = udp_tx_allowed && (now - s_last_udp_sensor_ms >= 800);
        if (send_udp_now) s_last_udp_sensor_ms = now;
        WiFiUDP* udp_target = send_udp_now ? &udp : nullptr;
        sensors.broadcastTelemetry(udp_target, g_server_ip, UDP_TELEMETRY_PORT, g_speaker_online, g_oled_online, g_mic_online, g_mic_active_listening, g_mic_last_peak);
    }

    // ⚡ Broadcast Battery Telemetry (Every 500ms on Serial, plus UDP every 1000ms when PC Server is online & not in ENOMEM backoff)
    static unsigned long s_last_bat_telemetry_ms = 0;
    static unsigned long s_last_udp_bat_ms = 0;
    if (now - s_last_bat_telemetry_ms >= 500) {
        s_last_bat_telemetry_ms = now;
        bool send_bat_udp = udp_tx_allowed && (now - s_last_udp_bat_ms >= 1000);
        if (send_bat_udp) s_last_udp_bat_ms = now;
        WiFiUDP* udp_target = send_bat_udp ? &udp : nullptr;
        power.broadcastTelemetry(udp_target, g_server_ip, UDP_TELEMETRY_PORT);
    }

    // 💡 Sync live Lighting State (pwr/br/cct/mode) back to PC Server on change or every 1000ms (fixes State Desync!)
    if (udp_tx_allowed) {
        static int s_last_sent_pwr = -1;
        static int s_last_sent_br = -1;
        static int s_last_sent_cct = -1;
        static int s_last_sent_mode = -1;
        static unsigned long s_last_lamp_sync_ms = 0;
        int cur_br = lighting.getBrightness();
        int cur_pwr = (cur_br > 0) ? 1 : 0;
        int cur_cct = lighting.getCct();
        int cur_mode = lighting.getMode();
        bool changed = (cur_pwr != s_last_sent_pwr || cur_br != s_last_sent_br ||
                        cur_cct != s_last_sent_cct || cur_mode != s_last_sent_mode);
        if (changed || (now - s_last_lamp_sync_ms >= 1000)) {
            s_last_lamp_sync_ms = now;
            char lamp_buf[96];
            snprintf(lamp_buf, sizeof(lamp_buf),
                     "{\"type\":\"LAMP_STATE\",\"pwr\":%d,\"br\":%d,\"cct\":%d,\"mode\":%d}",
                     cur_pwr, cur_br, cur_cct, cur_mode);
            udp.beginPacket(g_server_ip, UDP_TELEMETRY_PORT);
            udp.write((const uint8_t*)lamp_buf, strlen(lamp_buf));
            if (udp.endPacket()) {
                s_last_sent_pwr = cur_pwr;
                s_last_sent_br = cur_br;
                s_last_sent_cct = cur_cct;
                s_last_sent_mode = cur_mode;
            } else {
                g_udp_backoff_until_ms = now + 400;
            }
        }
    }

    // Cooperative 2ms yield on Core 1: feeds IDLE1 Watchdog (eliminates TG0WDT_SYS_RST!),
    // gives mic_stream_task clean scheduling headroom, and cuts idle CPU load & heat dramatically.
    vTaskDelay(pdMS_TO_TICKS(2));
}
