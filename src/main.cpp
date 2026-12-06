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
volatile int16_t g_mic_last_peak = 0;
volatile int32_t g_mic_max_l = 0;
volatile int32_t g_mic_max_r = 0;
volatile int g_mic_last_res = -999;
volatile uint32_t g_mic_last_bytes_read = 0;
volatile int32_t g_mic_s0 = 0;
volatile int32_t g_mic_s1 = 0;
volatile int32_t g_mic_max_raw = 0;

// Wi-Fi Config
const char* WIFI_SSID = "Nemo";
const char* WIFI_PASS = "Nemo@271105";
const IPAddress BROADCAST_IP(255, 255, 255, 255);

WiFiUDP udp;
WiFiUDP udp_audio;
WiFiUDP udp_speaker;
volatile bool g_udp_ready = false;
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
            } else if (cmd == "CHECK_MIC") {
                Serial.printf("[MIC_CHECK] res=%d, bytes=%u, peak=%d, max_raw=%ld, s0=%ld, s1=%ld\n",
                              g_mic_last_res, g_mic_last_bytes_read, (int)g_mic_last_peak, (long)g_mic_max_raw, (long)g_mic_s0, (long)g_mic_s1);
            } else if (cmd == "[RESET_OLED]" || cmd == "RESET_OLED" || cmd == "REINIT_OLED") {
                init_oled_display();
                Serial.println(F("[OLED] Re-initialized SSD1306 via command."));
            } else if (cmd == "SHOW_QR" || cmd == "[SHOW_QR]") {
                lighting.setQrScreenActive(true);
                ensure_clean_softap_dhcp();
                start_captive_portal_dns();
                Serial.println(F("[OLED] Wi-Fi QR Screen OPENED via Serial."));
            } else if (cmd == "HIDE_QR" || cmd == "[HIDE_QR]") {
                lighting.setQrScreenActive(false);
                Serial.println(F("[OLED] Wi-Fi QR Screen CLOSED via Serial."));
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
    setCpuFrequencyMhz(160); // 160MHz eliminates overheating, cuts power ~40% while preserving full APB/I2S/PWM clock accuracy
    Serial.setRxBufferSize(16384); // Expand USB-CDC RX buffer to 16KB to prevent ANY byte loss
    Serial.begin(115200);
    delay(1000);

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

    // 3. 🔒 INITIALIZE LOCKED SENSORS SUBSYSTEM FIRST (BME280 + VL53L0X + PIR)
    // Initializing sensors on virgin 100kHz bus ensures VL53L0X boots with zero bus contention
    sensors.begin(&Wire);

    // 4. Initialize SSD1306 OLED (0x3C / 0x3D)
    init_oled_display();

    // 5. Initialize MAX98357A I2S Audio Amplifier (GPIO 10=BCLK, 11=LRC, 12=DIN)
    init_i2s_speaker();
    play_startup_chime(); // Startup chime
    delay(150);
    play_boot_voice();    // AI Voice: "Chào bạn, Tôi là trợ lý đèn thông minh"

    // 6. Initialize INMP441 I2S Microphone (WS=GPIO 4, SCK=GPIO 5, SD=GPIO 6 on I2S_NUM_0)
    init_i2s_microphone();
    // Pin mic task to Core 1 (same core as setup/I2S driver) with Priority 1 + cooperative yielding
    xTaskCreatePinnedToCore(mic_stream_task, "mic_stream", 4096, NULL, 1, NULL, 1);

    // 7. Initialize Lighting & Rotary Subsystem (Module 3)
    lighting.begin(play_tone, []() {
        power.calibrateFull();
    });

    // 8. Initialize Power Management Subsystem (Module 3: INA219 + Coulomb Counter)
    power.begin(&Wire);

    // 9. Connect Wi-Fi in dual Station + SoftAP mode (Enables direct phone connection without any router!)
    WiFi.mode(WIFI_AP_STA);
    WiFi.setTxPower(WIFI_POWER_8_5dBm); // Cap RF TX power on ESP32-S3 SuperMini to prevent 3.3V rail droop & I2C/OLED EMI glitches
    WiFi.setAutoReconnect(false);       // Prevent 4-second 1.13s active-scan power spikes when saved router is out of range
    WiFi.softAPConfig(IPAddress(192, 168, 4, 1), IPAddress(192, 168, 4, 1), IPAddress(255, 255, 255, 0));
    WiFi.softAP("SmartLamp-AI", "12345678", 1, 0, 4); // Standalone Access Point at 192.168.4.1 (Ch 1, DHCP clean)
    WiFi.setSleep(false); // Disable modem sleep to prevent latency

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

    // 10. Initialize Standalone Embedded Web Server (Port 80 + mDNS http://smartlamp.local)
    init_embedded_web_server();

    // 11. Initialize Edge-First Offline Reflex Engine & Auto LAN Discovery
    offline_reflex.begin();
    lan_discovery.begin();
}

void loop() {
    unsigned long now = millis();

    // 🌐 Handle Standalone Embedded Web Server & Captive Portal DNS
    process_captive_portal_dns();
    if (update_wifi_reconnect_state() && lighting.isQrScreenActive()) {
        lighting.setQrScreenActive(false); // Auto-close QR screen after new Wi-Fi succeeds
    }
    handle_embedded_web_server_client();

    // 🔒 Fast/Slow Sensor Polling & Hysteresis Filtering (Handled by locked module)
    sensors.update();

    // 💡 Update Rotary Knob, Debounce & Dual-Channel PWM (Module 3)
    static bool s_prev_qr_active = false;
    lighting.update();
    if (lighting.isQrScreenActive() && !s_prev_qr_active) {
        // Only isolate SoftAP/DNS when Home Wi-Fi is NOT connected (otherwise keep Home Wi-Fi alive for http://smartlamp.local QR!)
        if (WiFi.status() != WL_CONNECTED) {
            ensure_clean_softap_dhcp();
            start_captive_portal_dns();
        }
    } else if (!lighting.isQrScreenActive() && s_prev_qr_active) {
        // User exited QR screen without saving new Wi-Fi -> Resume stored STA Wi-Fi if disconnected
        if (!is_wifi_reconnecting() && WiFi.status() != WL_CONNECTED) {
            String saved_ssid = WIFI_SSID;
            String saved_pass = WIFI_PASS;
            load_stored_wifi(saved_ssid, saved_pass);
            WiFi.begin(saved_ssid.c_str(), saved_pass.c_str());
            Serial.printf("[CAPTIVE_PORTAL] Exited QR -> Resuming STA Wi-Fi '%s'...\n", saved_ssid.c_str());
        }
    }
    s_prev_qr_active = lighting.isQrScreenActive();

    // ⚡ Update Power Management, INA219 Sampling & UVLO Protection (Module 3)
    power.update();
    if (power.getPowerSource() == POWER_SRC_BATTERY && power.isCritical()) {
        lighting.capBrightness(0);
    } else if (power.getPowerSource() == POWER_SRC_BATTERY && power.isLowBattery()) {
        lighting.capBrightness(20);
    }

    // 🧠 Update Edge-First Offline Reflex Logic (Feature 2)
    offline_reflex.update();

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
        Serial.printf("[LAMP_NET] Ready=%d, WF_Stat=%d, IP=%s, Subnet=%s, Server=%s\n",
                      g_udp_ready ? 1 : 0, (int)WiFi.status(),
                      WiFi.localIP().toString().c_str(),
                      WiFi.broadcastIP().toString().c_str(),
                      g_server_ip.toString().c_str());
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
                if (pkt.startsWith("[VOICE_START:")) {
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
        g_last_oled_ms = now;
        lighting.clearDisplayRefresh();
        update_oled_display();
    }

    // Only transmit UDP telemetry when an active PC Server has paired & sent heartbeat (eliminates 1.3s ARP stall!)
    bool pc_server_active = (g_udp_ready && WiFi.status() == WL_CONNECTED &&
                             g_server_ip != IPAddress(0, 0, 0, 0) && !offline_reflex.isOffline());

    // 🔒 Broadcast Telemetry (every 100ms on Serial, plus UDP only when PC Server is online)
    static unsigned long s_last_telemetry_call_ms = 0;
    if (now - s_last_telemetry_call_ms >= 100) {
        s_last_telemetry_call_ms = now;
        WiFiUDP* udp_target = pc_server_active ? &udp : nullptr;
        sensors.broadcastTelemetry(udp_target, g_server_ip, UDP_TELEMETRY_PORT, g_speaker_online, g_oled_online, g_mic_online, g_mic_active_listening, g_mic_last_peak);
    }

    // ⚡ Broadcast Battery Telemetry (Every 500ms on Serial, plus UDP only when PC Server is online)
    static unsigned long s_last_bat_telemetry_ms = 0;
    if (now - s_last_bat_telemetry_ms >= 500) {
        s_last_bat_telemetry_ms = now;
        WiFiUDP* udp_target = pc_server_active ? &udp : nullptr;
        power.broadcastTelemetry(udp_target, g_server_ip, UDP_TELEMETRY_PORT);
    }
}
