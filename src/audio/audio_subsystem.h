#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include "driver/i2s.h"
#include "../config/hardware_pins.h"
#include "../boot_voice_data.h"
#include "../ui/oled_dashboard.h"

/*
 * ======================================================================================
 *   SMART DESK LAMP — AUDIO SUBSYSTEM (I2S SPEAKER & I2S MICROPHONE)
 *   - MAX98357A I2S Mono 3W Amplifier on I2S_NUM_1
 *   - INMP441 I2S Microphone with 6-stage DSP & Acoustic VAD on I2S_NUM_0
 *   - Non-blocking tone synthesizer, chime player, and PROGMEM voice playback
 * ======================================================================================
 */

extern IPAddress g_server_ip;
extern WiFiUDP udp_audio;
extern WiFiUDP udp_speaker;
extern volatile bool g_udp_ready;

extern bool g_speaker_online;
extern bool g_mic_online;
extern volatile bool g_mic_active_listening;
extern volatile int16_t g_mic_last_peak;
extern volatile int32_t g_mic_max_l;
extern volatile int32_t g_mic_max_r;
extern volatile int g_mic_last_res;
extern volatile uint32_t g_mic_last_bytes_read;
extern volatile int32_t g_mic_s0;
extern volatile int32_t g_mic_s1;
extern volatile int32_t g_mic_max_raw;

#define VOICE_RAM_BUFFER_MAX (32 * 1024) // 32KB = 1.0s audio buffer (frees 32KB SRAM for FreeRTOS)
static uint8_t s_voice_ram_buffer[VOICE_RAM_BUFFER_MAX];

inline void init_i2s_speaker() {
    Serial.println("[MAX98357A] Initializing I2S Speaker (BCLK=10, LRC=11, DIN=12)...");
    i2s_config_t i2s_config = {
        .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
        .sample_rate = 16000,
        .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
        .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count = 12,
        .dma_buf_len = 256,
        .use_apll = false,
        .tx_desc_auto_clear = true
    };
    i2s_pin_config_t pin_config = {
        .bck_io_num = PIN_I2S_BCLK,
        .ws_io_num = PIN_I2S_LRC,
        .data_out_num = PIN_I2S_DIN,
        .data_in_num = I2S_PIN_NO_CHANGE
    };
    esp_err_t err = i2s_driver_install(I2S_NUM_1, &i2s_config, 0, NULL);
    if (err == ESP_OK) {
        i2s_set_pin(I2S_NUM_1, &pin_config);
        i2s_zero_dma_buffer(I2S_NUM_1);

        // Ensure strong high-fidelity drive capability for I2S clocks & data on jumper wires
        gpio_set_drive_capability((gpio_num_t)PIN_I2S_BCLK, GPIO_DRIVE_CAP_3);
        gpio_set_drive_capability((gpio_num_t)PIN_I2S_LRC, GPIO_DRIVE_CAP_3);
        gpio_set_drive_capability((gpio_num_t)PIN_I2S_DIN, GPIO_DRIVE_CAP_3);

        // Stop I2S clocks when idle so MAX98357A enters hardware auto-shutdown (kills idle ticks & 16kHz whine!)
        i2s_stop(I2S_NUM_1);
        g_speaker_online = true;
        Serial.println("[MAX98357A] I2S Speaker ONLINE (Auto-Shutdown on Idle)!");
    } else {
        Serial.printf("[MAX98357A] I2S Driver install failed: %d\n", err);
    }
}

inline void init_i2s_microphone() {
    Serial.println("[INMP441] Initializing I2S Microphone (WS=4, SCK=5, SD=6 on I2S_NUM_0)...");
    i2s_config_t mic_config = {
        .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
        .sample_rate = 16000,
        .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT, // Critical: INMP441 transmits 24-bit in 32-bit slot
        .channel_format = I2S_CHANNEL_FMT_ONLY_LEFT,  // L/R tied to GND
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count = 8,
        .dma_buf_len = 256,
        .use_apll = false,
        .tx_desc_auto_clear = false
    };
    i2s_pin_config_t pin_config = {
        .bck_io_num = PIN_MIC_SCK,
        .ws_io_num = PIN_MIC_WS,
        .data_out_num = I2S_PIN_NO_CHANGE,
        .data_in_num = PIN_MIC_SD
    };
    esp_err_t err = i2s_driver_install(I2S_NUM_0, &mic_config, 0, NULL);
    if (err == ESP_OK) {
        i2s_set_pin(I2S_NUM_0, &pin_config);
        i2s_zero_dma_buffer(I2S_NUM_0);
        g_mic_online = true;
        Serial.println("[INMP441] I2S Microphone ONLINE (32-bit DMA Capture)!");
    } else {
        Serial.printf("[INMP441] I2S Driver install failed: %d\n", err);
    }
}

inline void mic_stream_task(void* pvParameters) {
    static int32_t raw_buffer[256];
    static int16_t pcm_buffer[256];
    int32_t dc_offset = 0;
    int16_t med_prev1 = 0;
    int16_t med_prev2 = 0;
    int32_t lpf_val = 0;
    int16_t notch_delay1 = 0;
    int16_t notch_delay2 = 0;
    int16_t notch_delay3 = 0;
    unsigned long voice_hangover_until_ms = 0;

    while (1) {
        if (!g_mic_online) {
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }

        unsigned long now = millis();
        g_mic_active_listening = true;

        size_t bytes_read = 0;
        esp_err_t res = i2s_read(I2S_NUM_0, raw_buffer, sizeof(raw_buffer), &bytes_read, pdMS_TO_TICKS(100));
        g_mic_last_res = (int)res;
        g_mic_last_bytes_read = (uint32_t)bytes_read;
        if (res == ESP_OK && bytes_read > 0) {
            size_t samples = bytes_read / 4;
            int16_t max_peak = 0;
            uint32_t sum_abs = 0;
            size_t count_above_thresh = 0;

            for (size_t i = 0; i < samples; i++) {
                // 1. INMP441 24-bit audio in 32-bit I2S slot:
                int32_t s24 = raw_buffer[i] >> 8;

                // 2. DC Blocking Filter (alpha ~ 0.992) to eliminate static DC bias
                dc_offset = (int32_t)((dc_offset * 127 + s24) / 128);
                s24 -= dc_offset;

                // 3. Balanced Far-Field Gain (shift >> 7 = +6dB)
                int32_t s16_calc = s24 >> 7;
                if (s16_calc > 32767) s16_calc = 32767;
                if (s16_calc < -32768) s16_calc = -32768;
                int16_t raw_s16 = (int16_t)s16_calc;

                // 4. Anti-Glitch 3-Point Median Filter (swallows 1-sample spikes from MOSFET PWM switching edges)
                int16_t med_s16;
                if ((med_prev2 <= med_prev1 && med_prev1 <= raw_s16) || (raw_s16 <= med_prev1 && med_prev1 <= med_prev2)) {
                    med_s16 = med_prev1;
                } else if ((med_prev1 <= med_prev2 && med_prev2 <= raw_s16) || (raw_s16 <= med_prev2 && med_prev2 <= med_prev1)) {
                    med_s16 = med_prev2;
                } else {
                    med_s16 = raw_s16;
                }
                med_prev2 = med_prev1;
                med_prev1 = raw_s16;

                // 5. 1st-Order IIR Low-Pass Filter (~3.5kHz cutoff to remove high-frequency switching hash)
                lpf_val = (int32_t)((lpf_val * 40 + (int32_t)med_s16 * 60) / 100);
                int16_t clean_s16 = (int16_t)lpf_val;

                // 6. 4-Point Dual-Zero FIR Notch Filter (Zeros at 4000Hz and 8000Hz)
                int16_t notch_s16 = (int16_t)(((int32_t)clean_s16 + notch_delay1 + notch_delay2 + notch_delay3) / 4);
                notch_delay3 = notch_delay2;
                notch_delay2 = notch_delay1;
                notch_delay1 = clean_s16;

                pcm_buffer[i] = notch_s16;
                int16_t abs_s = abs(notch_s16);
                if (abs_s > max_peak) max_peak = abs_s;
                sum_abs += abs_s;
                if (abs_s >= 250) count_above_thresh++;
            }

            int32_t mr = 0;
            for (size_t i = 0; i < samples; i++) {
                if (abs(raw_buffer[i]) > mr) mr = abs(raw_buffer[i]);
            }
            g_mic_s0 = raw_buffer[0];
            g_mic_s1 = raw_buffer[1];
            g_mic_max_raw = mr;
            g_mic_last_peak = max_peak;

            // Multi-sample Acoustic VAD
            uint32_t mae = (samples > 0) ? (sum_abs / samples) : 0;
            bool is_voice_frame = (max_peak >= 320 && mae >= 45 && count_above_thresh >= 8);
            if (is_voice_frame) {
                voice_hangover_until_ms = now + 1800; // Hold open for 1.8s
            }

            // Stream PCM audio chunk over Wi-Fi UDP
            static int16_t tx_buffer[512];
            static size_t tx_count = 0;

            for (size_t s = 0; s < samples && tx_count < 512; s++) {
                tx_buffer[tx_count++] = pcm_buffer[s];
            }

            if (tx_count >= 512) {
                static unsigned long last_idle_audio_ms = 0;
                bool should_send_audio = false;
                if (now < voice_hangover_until_ms) {
                    should_send_audio = true;
                } else if (now - last_idle_audio_ms >= 500) {
                    last_idle_audio_ms = now;
                    should_send_audio = true;
                }

                if (should_send_audio && WiFi.status() == WL_CONNECTED && g_udp_ready) {
                    IPAddress target = (g_server_ip != IPAddress(0, 0, 0, 0)) ? g_server_ip : WiFi.broadcastIP();
                    if (target != IPAddress(0, 0, 0, 0)) {
                        udp_audio.beginPacket(target, UDP_AUDIO_PORT);
                        udp_audio.write((const uint8_t*)tx_buffer, tx_count * 2);
                        if (!udp_audio.endPacket()) {
                            vTaskDelay(pdMS_TO_TICKS(15));
                        }
                    }
                }
                tx_count = 0;
            }
            vTaskDelay(pdMS_TO_TICKS(4)); // Yield CPU to let FreeRTOS IDLE task & LwIP stack feed watchdogs!
        } else {
            vTaskDelay(pdMS_TO_TICKS(10));
        }
    }
}

inline void stream_audio_from_serial(uint32_t total_bytes) {
    if (!g_speaker_online) return;

    Serial.println("ACK_READY");
    Serial.flush();

    uint32_t to_receive = min(total_bytes, (uint32_t)VOICE_RAM_BUFFER_MAX);
    to_receive &= (~1); // Strict 16-bit alignment
    uint32_t received = 0;
    unsigned long last_rx_ms = millis();

    Serial.setTimeout(500);
    while (received < to_receive && (millis() - last_rx_ms < 15000)) {
        size_t want = min((size_t)512, (size_t)(to_receive - received));
        size_t n = Serial.readBytes((char*)(s_voice_ram_buffer + received), want);
        if (n > 0) {
            received += n;
            last_rx_ms = millis();
        } else {
            delayMicroseconds(200);
        }
    }

    if (total_bytes > to_receive) {
        uint32_t excess = total_bytes - to_receive;
        while (excess > 0 && (millis() - last_rx_ms < 1200)) {
            int avail = Serial.available();
            if (avail > 0) {
                char dump[128];
                size_t n = Serial.readBytes(dump, min((size_t)avail, sizeof(dump)));
                excess -= n;
                last_rx_ms = millis();
            } else {
                delayMicroseconds(200);
            }
        }
    }

    Serial.printf("[AUDIO RX DONE] Target: %u, Got: %u bytes\n", to_receive, received);
    Serial.flush();

    if (received < 4) return;

    i2s_start(I2S_NUM_1);
    i2s_zero_dma_buffer(I2S_NUM_1);
    int16_t* pcm16 = (int16_t*)s_voice_ram_buffer;
    size_t total_samples = received / 2;
    int16_t stereo_chunk[128 * 2];

    for (size_t i = 0; i < total_samples; i += 128) {
        size_t chunk_count = min((size_t)128, total_samples - i);
        for (size_t j = 0; j < chunk_count; j++) {
            int32_t val = (int32_t)pcm16[i + j] * 4;
            int16_t s = (int16_t)constrain(val, -29000, 29000);
            stereo_chunk[j * 2]     = s;
            stereo_chunk[j * 2 + 1] = s;
        }
        size_t written = 0;
        i2s_write(I2S_NUM_1, stereo_chunk, chunk_count * 4, &written, pdMS_TO_TICKS(100));
    }

    delay(200);
    i2s_zero_dma_buffer(I2S_NUM_1);
    i2s_stop(I2S_NUM_1);
}

inline void stream_audio_from_udp(uint32_t total_bytes) {
    if (!g_speaker_online) return;

    uint32_t to_receive = min(total_bytes, (uint32_t)VOICE_RAM_BUFFER_MAX);
    to_receive &= (~1);
    uint32_t received = 0;
    unsigned long last_rx_ms = millis();

    while (received < to_receive && (millis() - last_rx_ms < 15000)) {
        int packet_size = udp_speaker.parsePacket();
        if (packet_size > 0) {
            int want = min((int)packet_size, (int)(to_receive - received));
            int n = udp_speaker.read((char*)(s_voice_ram_buffer + received), want);
            if (n > 0) {
                received += n;
                last_rx_ms = millis();
            }
        } else {
            delayMicroseconds(200);
        }
    }

    Serial.printf("[UDP AUDIO RX DONE] Target: %u, Got: %u bytes\n", to_receive, received);

    if (received < 4) return;

    i2s_start(I2S_NUM_1);
    i2s_zero_dma_buffer(I2S_NUM_1);
    int16_t* pcm16 = (int16_t*)s_voice_ram_buffer;
    size_t total_samples = received / 2;
    int16_t stereo_chunk[128 * 2];

    for (size_t i = 0; i < total_samples; i += 128) {
        size_t count = min((size_t)128, total_samples - i);
        for (size_t j = 0; j < count; j++) {
            int32_t val = (int32_t)pcm16[i + j] * 4;
            int16_t s = (int16_t)constrain(val, -29000, 29000);
            stereo_chunk[j * 2]     = s;
            stereo_chunk[j * 2 + 1] = s;
        }
        size_t written = 0;
        i2s_write(I2S_NUM_1, stereo_chunk, count * 4, &written, pdMS_TO_TICKS(100));
    }

    delay(200);
    i2s_zero_dma_buffer(I2S_NUM_1);
    i2s_stop(I2S_NUM_1);
}

inline void play_tone(float freq_hz, uint32_t duration_ms, float volume = 0.5f) {
    if (!g_speaker_online) return;
    i2s_start(I2S_NUM_1);
    const uint32_t sample_rate = 16000;
    uint32_t total_samples = (sample_rate * duration_ms) / 1000;
    int16_t buffer[128 * 2];
    size_t bytes_written = 0;
    
    float phase = 0.0f;
    float phase_step = (2.0f * PI * freq_hz) / sample_rate;
    
    uint32_t samples_generated = 0;
    while (samples_generated < total_samples) {
        uint32_t chunk_samples = min((uint32_t)128, total_samples - samples_generated);
        for (uint32_t i = 0; i < chunk_samples; i++) {
            float env = 1.0f;
            // Smooth attack & decay to prevent clicking
            if (samples_generated + i < 150) {
                env = (float)(samples_generated + i) / 150.0f;
            } else if (total_samples - (samples_generated + i) < 150) {
                env = (float)(total_samples - (samples_generated + i)) / 150.0f;
            }
            int16_t sample = (int16_t)(sinf(phase) * 26000.0f * volume * env);
            buffer[i * 2] = sample;
            buffer[i * 2 + 1] = sample;
            phase += phase_step;
            if (phase >= 2.0f * PI) phase -= 2.0f * PI;
        }
        i2s_write(I2S_NUM_1, buffer, chunk_samples * 4, &bytes_written, pdMS_TO_TICKS(100));
        samples_generated += chunk_samples;
    }
    // Wait for DMA tail to drain before zeroing so short chimes (<192ms) actually play audibly
    delay(min((uint32_t)120, duration_ms));
    i2s_zero_dma_buffer(I2S_NUM_1);
    i2s_stop(I2S_NUM_1);
}

inline void play_startup_chime() {
    if (!g_speaker_online) return;
    Serial.println("[AUDIO] Playing gentle test chime (C5 -> E5 -> G5 -> C6)...");
    // Safe low-current amplitude (0.20..0.25) prevents 5V/3.3V breadboard rail sag & OLED glitches
    play_tone(523.25f, 100, 0.20f); // C5
    delay(20);
    play_tone(659.25f, 100, 0.20f); // E5
    delay(20);
    play_tone(783.99f, 100, 0.22f); // G5
    delay(20);
    play_tone(1046.50f, 180, 0.25f); // C6
    Serial.println("[AUDIO] Startup chime completed.");
}

inline void play_boot_voice() {
    if (!g_speaker_online) return;
    Serial.println("[AUDIO] Playing boot voice announcement: 'Chào bạn, Tôi là trợ lý đèn thông minh'...");

    show_boot_voice_screen();

    i2s_start(I2S_NUM_1);
    i2s_zero_dma_buffer(I2S_NUM_1);

    // Stream 16kHz 16-bit Mono samples from Flash PROGMEM directly to I2S DMA in 128-sample chunks with 6x hardware gain boost
    int16_t stereo_chunk[128 * 2];
    for (size_t i = 0; i < BOOT_VOICE_SAMPLE_COUNT; i += 128) {
        size_t count = min((size_t)128, (size_t)(BOOT_VOICE_SAMPLE_COUNT - i));
        for (size_t j = 0; j < count; j++) {
            int32_t val = (int32_t)boot_voice_pcm[i + j] * 6;
            int16_t s = (int16_t)constrain(val, -28000, 28000);
            stereo_chunk[j * 2]     = s;
            stereo_chunk[j * 2 + 1] = s;
        }
        size_t written = 0;
        i2s_write(I2S_NUM_1, stereo_chunk, count * 4, &written, pdMS_TO_TICKS(100));
    }

    delay(250);
    i2s_zero_dma_buffer(I2S_NUM_1);
    i2s_stop(I2S_NUM_1);
    Serial.println("[AUDIO] Boot voice finished.");
}
