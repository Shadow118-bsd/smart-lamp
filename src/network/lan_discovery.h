#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include "../config/hardware_pins.h"

/*
 * ======================================================================================
 *   SMART DESK LAMP — AUTO LAN DISCOVERY SUBSYSTEM (FEATURE 3)
 *   Enables 1-Click Zero-Configuration Handshake between PC Local Server and ESP32:
 *     - Listens for [SHINE_DISCOVER] on UDP port 12346
 *     - Dynamically binds g_server_ip to PC server's local LAN IP
 *     - Sends unicast [SHINE_ACK:ip=...,mac=...,name=SmartLamp-AI,status=ready]
 * ======================================================================================
 */

extern IPAddress g_server_ip;
extern WiFiUDP udp;

class LanDiscoveryService {
public:
    LanDiscoveryService()
        : m_is_paired(false),
          m_last_discover_reply_ms(0),
          m_paired_server_ip(0, 0, 0, 0) {}

    void begin() {
        m_is_paired = false;
        Serial.println(F("[LAN_DISCOVERY] Auto-Discovery Service READY on UDP port 12346!"));
    }

    bool isPaired() const {
        return m_is_paired;
    }

    IPAddress getPairedServerIp() const {
        return m_paired_server_ip;
    }

    // Handles incoming UDP packet on telemetry/discovery port (12346)
    bool handlePacket(const String& packet, IPAddress senderIp, uint16_t senderPort) {
        if (packet.startsWith("[SHINE_DISCOVER]")) {
            m_paired_server_ip = senderIp;
            g_server_ip = senderIp;
            m_is_paired = true;
            m_last_discover_reply_ms = millis();

            // Construct standard discovery ACK packet
            String ack = "[SHINE_ACK:ip=" + WiFi.localIP().toString() +
                         ",mac=" + WiFi.macAddress() +
                         ",name=SmartLamp-AI,version=1.0,status=ready]";

            udp.beginPacket(senderIp, senderPort);
            udp.write((const uint8_t*)ack.c_str(), ack.length());
            udp.endPacket();

            Serial.printf("[LAN_DISCOVERY] Paired with PC Server at %s:%u! Sent ACK: %s\n",
                          senderIp.toString().c_str(), senderPort, ack.c_str());
            return true;
        }
        return false;
    }

private:
    bool m_is_paired;
    unsigned long m_last_discover_reply_ms;
    IPAddress m_paired_server_ip;
};

// Global extern instance
extern LanDiscoveryService lan_discovery;
