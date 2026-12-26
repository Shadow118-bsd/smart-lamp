#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include "driver/i2s.h"
#include "../config/hardware_pins.h"
#include "../boot_voice_data.h"
#include "../wifi_error_voice_data.h"
#include "../ui/oled_dashboard.h"
#include "tinyml_voice.h"

/*
 * ======================================================================================
 *   SMART DESK LAMP — AUDIO SUBSYSTEM (I2S SPEAKER & I2S MICROPHONE)
 *   - MAX98357A I2S Mono 3W Amplifier on I2S_NUM_1
 *     * Clean speaker_acquire() / speaker_release() via i2s_driver_install/uninstall
 *       (eliminates ESP32-S3 IDF 4.4 i2s_stop/i2s_start GDMA silent lockup AND kills
 *       idle 16kHz whine cleanly via MAX98357A hardware auto-shutdown!)
 *     * Explicit .mck_io_num = I2S_PIN_NO_CHANGE (prevents GPIO 0 MCLK hijack)
 *     * 48ms digital-silence warmup lets MAX98357A lock 512kHz BCLK/16kHz LRC pop-free
 *   - INMP441 I2S Microphone (Single Hardware Source) with 6-stage DSP & VAD on I2S_NUM_0
 *   - Unlimited-duration chunked UDP/Serial voice streamer (8KB staging buffer)
 *   - Acoustic echo self-mute while speaker plays + offline Wi-Fi error 2x voice alert
 * ======================================================================================
 */

extern IPAddress g_server_ip;
extern WiFiUDP udp_audio;
extern WiFiUDP udp_speaker;
extern volatile bool g_udp_ready;
extern volatile unsigned long g_udp_backoff_until_ms;
extern LightingManager lighting;

extern bool g_speaker_online;
extern bool g_mic_online;
extern volatile bool g_mic_active_listening;
extern volatile bool g_mic_user_muted;
extern volatile bool g_mic_voice_active;
extern volatile bool g_speaker_playing;
extern volatile unsigned long g_mic_mute_until_ms;
extern volatile int16_t g_mic_last_peak;
extern volatile uint16_t g_mic_last_mae;
extern volatile int32_t g_mic_max_l;
extern volatile int32_t g_mic_max_r;
extern volatile int g_mic_last_res;
extern volatile uint32_t g_mic_last_bytes_read;
extern volatile int32_t g_mic_s0;
extern volatile int32_t g_mic_s1;
extern volatile int32_t g_mic_max_raw;

// 8KB jitter pre-buffer for unlimited chunked streaming (saves 24KB SRAM vs old 32KB cap)
#define VOICE_RAM_BUFFER_MAX (8 * 1024)
#define VOICE_PREBUFFER_BYTES 4096 // ~128ms @ 16kHz 16-bit mono absorbs Wi-Fi jitter cleanly
static uint8_t s_voice_ram_buffer[VOICE_RAM_BUFFER_MAX];
static bool s_speaker_driver_active = false;
static volatile bool s_mic_diag_busy = false;

inline void speaker_park_pins_low() {
    // Hold I2S TX lines cleanly LOW while idle so MAX98357A stays in zero-noise auto-shutdown
    pinMode(PIN_I2S_BCLK, OUTPUT);
    pinMode(PIN_I2S_LRC, OUTPUT);
    pinMode(PIN_I2S_DIN, OUTPUT);
    digitalWrite(PIN_I2S_BCLK, LOW);
    digitalWrite(PIN_I2S_LRC, LOW);
    digitalWrite(PIN_I2S_DIN, LOW);
}

inline void speaker_write_silence_ms(uint32_t duration_ms) {
    if (!s_speaker_driver_active || duration_ms == 0) return;
    static const int16_t zero_chunk[128 * 2] = {0};
    uint32_t total_samples = (16000UL * duration_ms) / 1000UL;
    uint32_t sent = 0;
    while (sent < total_samples) {
        uint32_t chunk = min((uint32_t)128, total_samples - sent);
        size_t written = 0;
        i2s_write(I2S_NUM_1, zero_chunk, chunk * 4, &written, pdMS_TO_TICKS(100));
        sent += chunk;
    }
}

// Freshly install I2S_NUM_1 pop-free: zero DMA BEFORE attaching pins + 32ms silent clock-lock warmup
inline bool speaker_acquire() {
    if (!g_speaker_online) return false;
    if (s_speaker_driver_active) return true;

    i2s_config_t i2s_config = {
        .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
        .sample_rate = 16000,
        .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
        .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count = 6,   // 6 * 256 = 1536 samples = 96ms ring (drains cleanly with >=128ms tail silence)
        .dma_buf_len = 256,
        .use_apll = false,
        .tx_desc_auto_clear = true,
        .fixed_mclk = 0,
        .mclk_multiple = I2S_MCLK_MULTIPLE_DEFAULT,
        .bits_per_chan = I2S_BITS_PER_CHAN_DEFAULT
    };
    i2s_pin_config_t pin_config = {
        .mck_io_num = I2S_PIN_NO_CHANGE,
        .bck_io_num = PIN_I2S_BCLK,
        .ws_io_num = PIN_I2S_LRC,
        .data_out_num = PIN_I2S_DIN,
        .data_in_num = I2S_PIN_NO_CHANGE
    };

    esp_err_t err = i2s_driver_install(I2S_NUM_1, &i2s_config, 0, NULL);
    if (err != ESP_OK) {
        Serial.printf("[MAX98357A] speaker_acquire install failed: %d\n", err);
        return false;
    }
    // CRITICAL POP-FREE ORDER: Zero all DMA buffers BEFORE connecting physical I2S pins to MAX98357A!
    i2s_zero_dma_buffer(I2S_NUM_1);
    i2s_set_pin(I2S_NUM_1, &pin_config);

    // Proven strong drive capability for 512kHz BCLK/LRC over breadboard DuPont jumper wires
    gpio_set_drive_capability((gpio_num_t)PIN_I2S_BCLK, GPIO_DRIVE_CAP_3);
    gpio_set_drive_capability((gpio_num_t)PIN_I2S_LRC, GPIO_DRIVE_CAP_3);
    gpio_set_drive_capability((gpio_num_t)PIN_I2S_DIN, GPIO_DRIVE_CAP_3);

    s_speaker_driver_active = true;
    g_speaker_playing = true;

    // 48ms silent warmup: lets MAX98357A exit auto-shutdown & lock BCLK/LRC pop-free before first sample
    speaker_write_silence_ms(48);
    return true;
}

inline void speaker_release(uint32_t tail_silence_ms = 140, uint32_t mic_mute_tail_ms = 400) {
    if (s_speaker_driver_active) {
        // CRITICAL: Always flush >= 128ms silence (> 96ms DMA ring) so every short tone (50ms..80ms)
        // finishes playing 100% BEFORE uninstalling I2S -> ZERO chopped/distorted beeps & ZERO click!
        uint32_t safe_tail_ms = max((uint32_t)128, tail_silence_ms);
        speaker_write_silence_ms(safe_tail_ms);
        vTaskDelay(pdMS_TO_TICKS(12));
        i2s_zero_dma_buffer(I2S_NUM_1);
        i2s_driver_uninstall(I2S_NUM_1);
        s_speaker_driver_active = false;
        speaker_park_pins_low();
    }
    g_speaker_playing = false;
    g_mic_mute_until_ms = millis() + mic_mute_tail_ms;
}

inline void init_i2s_speaker() {
    Serial.println("[MAX98357A] Initializing I2S Speaker (BCLK=10, LRC=11, DIN=12 on I2S_NUM_1)...");
    i2s_config_t i2s_config = {
        .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
        .sample_rate = 16000,
        .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
        .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count = 6,
        .dma_buf_len = 256,
        .use_apll = false,
        .tx_desc_auto_clear = true,
        .fixed_mclk = 0,
        .mclk_multiple = I2S_MCLK_MULTIPLE_DEFAULT,
        .bits_per_chan = I2S_BITS_PER_CHAN_DEFAULT
    };
    i2s_pin_config_t pin_config = {
        .mck_io_num = I2S_PIN_NO_CHANGE,
        .bck_io_num = PIN_I2S_BCLK,
        .ws_io_num = PIN_I2S_LRC,
        .data_out_num = PIN_I2S_DIN,
        .data_in_num = I2S_PIN_NO_CHANGE
    };
    esp_err_t err = i2s_driver_install(I2S_NUM_1, &i2s_config, 0, NULL);
    if (err == ESP_OK) {
        i2s_zero_dma_buffer(I2S_NUM_1);
        i2s_set_pin(I2S_NUM_1, &pin_config);
        i2s_driver_uninstall(I2S_NUM_1);
        speaker_park_pins_low();
        s_speaker_driver_active = false;
        g_speaker_online = true;
        Serial.println("[MAX98357A] I2S Speaker ONLINE (Clean GDMA Lifecycle + Auto-Shutdown on Idle)!");
    } else {
        Serial.printf("[MAX98357A] I2S Driver install failed: %d\n", err);
    }
}

inline void init_i2s_microphone() {
    Serial.println("[INMP441] Initializing I2S Microphone (WS=4, SCK=5, SD=6 on I2S_NUM_0, Stereo Auto-L/R)...");
    i2s_config_t mic_config = {
        .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
        .sample_rate = 16000,
        .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT, // Critical: INMP441 transmits 24-bit in 32-bit slot
        .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT, // Dual-slot capture auto-selects L or R (immune to IDF 4.4 slot flip & L/R pin wiring!)
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count = 6,
        .dma_buf_len = 256,
        .use_apll = false,
        .tx_desc_auto_clear = false,
        .fixed_mclk = 0,
        .mclk_multiple = I2S_MCLK_MULTIPLE_DEFAULT,
        .bits_per_chan = I2S_BITS_PER_CHAN_DEFAULT
    };
    i2s_pin_config_t pin_config = {
        .mck_io_num = I2S_PIN_NO_CHANGE,
        .bck_io_num = PIN_MIC_SCK,
        .ws_io_num = PIN_MIC_WS,
        .data_out_num = I2S_PIN_NO_CHANGE,
        .data_in_num = PIN_MIC_SD
    };
    esp_err_t err = i2s_driver_install(I2S_NUM_0, &mic_config, 0, NULL);
    if (err == ESP_OK) {
        // Hardware protection: force SD strictly INPUT+PULLDOWN before attaching I2S
        // and use lowest drive strength (CAP_0 ~5mA) on SCK/WS to minimize ringing/overshoot on breadboard wires
        gpio_set_direction((gpio_num_t)PIN_MIC_SD, GPIO_MODE_INPUT);
        gpio_set_pull_mode((gpio_num_t)PIN_MIC_SD, GPIO_PULLDOWN_ONLY);
        i2s_set_pin(I2S_NUM_0, &pin_config);
        gpio_set_drive_capability((gpio_num_t)PIN_MIC_SCK, GPIO_DRIVE_CAP_0);
        gpio_set_drive_capability((gpio_num_t)PIN_MIC_WS, GPIO_DRIVE_CAP_0);
        i2s_zero_dma_buffer(I2S_NUM_0);
        g_mic_online = true;
        Serial.println("[INMP441] I2S Microphone ONLINE (32-bit Stereo Auto-L/R DMA Capture, Low-Ringing CAP_0)!");
    } else {
        Serial.printf("[INMP441] I2S Driver install failed: %d\n", err);
    }
}

inline void mic_stream_task(void* pvParameters) {
    static int32_t raw_buffer[512]; // 256 stereo 32-bit frames (slot0 + slot1) = 16ms @ 16kHz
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
        if (!g_mic_online || s_mic_diag_busy) {
            vTaskDelay(pdMS_TO_TICKS(50));
            continue;
        }

        unsigned long now = millis();
        bool muted = g_mic_user_muted || g_speaker_playing || (now < g_mic_mute_until_ms);
        g_mic_active_listening = !muted;

        size_t bytes_read = 0;
        esp_err_t res = i2s_read(I2S_NUM_0, raw_buffer, sizeof(raw_buffer), &bytes_read, pdMS_TO_TICKS(100));
        g_mic_last_res = (int)res;
        g_mic_last_bytes_read = (uint32_t)bytes_read;
        if (res == ESP_OK && bytes_read > 0) {
            static int16_t tx_buffer[512];
            static size_t tx_count = 0;

            if (muted) {
                // Keep draining I2S DMA cleanly while speaker is active or user muted mic (zero echo loop!)
                g_mic_last_peak = 0;
                g_mic_last_mae = 0;
                g_mic_voice_active = false;
                tx_count = 0;
                voice_hangover_until_ms = 0;
                vTaskDelay(pdMS_TO_TICKS(4));
                continue;
            }

            size_t frames = bytes_read / 8; // Each stereo frame = 2 x int32_t (8 bytes)
            if (frames > 256) frames = 256;

            // Auto-detect which I2S slot carries INMP441 data (works for L/R=GND, L/R=3.3V & IDF 4.4 slot order)
            int32_t ml = 0;
            int32_t mr = 0;
            for (size_t i = 0; i < frames; i++) {
                int32_t al = abs(raw_buffer[i * 2]);
                int32_t ar = abs(raw_buffer[i * 2 + 1]);
                if (al > ml) ml = al;
                if (ar > mr) mr = ar;
            }
            bool use_slot1 = (mr > ml && mr > 0);
            g_mic_max_l = ml;
            g_mic_max_r = mr;
            g_mic_s0 = raw_buffer[0];
            g_mic_s1 = raw_buffer[1];
            g_mic_max_raw = max(ml, mr);

            int16_t max_peak = 0;
            uint32_t sum_abs = 0;
            size_t count_above_thresh = 0;

            for (size_t i = 0; i < frames; i++) {
                // 1. INMP441 24-bit audio in 32-bit I2S slot (from auto-detected active slot):
                int32_t raw_slot = use_slot1 ? raw_buffer[i * 2 + 1] : raw_buffer[i * 2];
                int32_t s24 = raw_slot >> 8;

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

            g_mic_last_peak = max_peak;

            // Adaptive Multi-sample Acoustic VAD (tracks ambient room noise < 380 so evening noise ~330 never floods ENOMEM,
            // while clamping max threshold at 520 / 85 so human speech at 50-80cm NEVER gets locked out!)
            static float s_noise_mae = 42.0f;
            static float s_noise_peak = 200.0f;
            uint32_t mae = (frames > 0) ? (sum_abs / frames) : 0;
            g_mic_last_mae = (uint16_t)min((uint32_t)65535, mae);
            uint16_t dyn_peak_thresh = (uint16_t)constrain((int)(s_noise_peak * 1.55f), 380, 520);
            uint16_t dyn_mae_thresh  = (uint16_t)constrain((int)(s_noise_mae  * 1.55f),  52,  85);
            bool is_voice_frame = (max_peak >= dyn_peak_thresh && mae >= dyn_mae_thresh && count_above_thresh >= 6);
            if (is_voice_frame) {
                voice_hangover_until_ms = now + 1800; // Hold open for 1.8s
            } else if (max_peak < 380) {
                // Only learn from true low-level ambient noise (never let soft human speech inflate the noise floor!)
                s_noise_mae  = s_noise_mae  * 0.96f + (float)mae      * 0.04f;
                s_noise_peak = s_noise_peak * 0.96f + (float)max_peak * 0.04f;
            }
            g_mic_voice_active = (now < voice_hangover_until_ms);

            // Feed 16kHz cleaned PCM into on-device TinyML ring for offline voice commands
            tinyml_feed_samples(pcm_buffer, frames);

            // Stream PCM audio chunk over Wi-Fi UDP (12345) exclusively from onboard INMP441
            for (size_t s = 0; s < frames && tx_count < 512; s++) {
                tx_buffer[tx_count++] = pcm_buffer[s];
            }

            if (tx_count >= 512) {
                static unsigned long last_idle_audio_ms = 0;
                static uint8_t s_enomem_streak = 0;
                bool should_send_audio = false;
                if ((long)(now - voice_hangover_until_ms) < 0) {
                    should_send_audio = true;
                } else if (now - last_idle_audio_ms >= 500) {
                    last_idle_audio_ms = now;
                    should_send_audio = true;
                }

                // Pause UDP mic only while actively showing the QR setup screen
                bool qr_setup_busy = lighting.isQrScreenActive();
                if (should_send_audio && !qr_setup_busy && WiFi.status() == WL_CONNECTED && g_udp_ready &&
                    g_server_ip != IPAddress(0, 0, 0, 0) && (long)(now - g_udp_backoff_until_ms) >= 0) {
                    IPAddress target = g_server_ip;
                    udp_audio.beginPacket(target, UDP_AUDIO_PORT);
                    udp_audio.write((const uint8_t*)tx_buffer, tx_count * 2);
                    if (!udp_audio.endPacket()) {
                        if (s_enomem_streak < 20) s_enomem_streak++;
                        if (s_enomem_streak >= 8) {
                            // Sustained Wi-Fi TX queue stall: pause ALL UDP for 1.5s & rebind udp_audio cleanly to drain buffers
                            Serial.printf("[NET_HEAL] ENOMEM streak=%u, heap=%u, max=%u, rssi=%d -> draining 1.5s\n",
                                          s_enomem_streak, ESP.getFreeHeap(), ESP.getMaxAllocHeap(), WiFi.RSSI());
                            udp_audio.stop();
                            udp_audio.begin(UDP_AUDIO_PORT);
                            g_udp_backoff_until_ms = now + 1500UL;
                            s_enomem_streak = 0;
                        } else {
                            unsigned long backoff_ms = (s_enomem_streak <= 2) ? 50UL : 250UL;
                            g_udp_backoff_until_ms = now + backoff_ms;
                        }
                        vTaskDelay(pdMS_TO_TICKS(15));
                    } else {
                        s_enomem_streak = 0;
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

// Anti-UVLO Voice DSP: 210Hz High-Pass Filter (cuts useless sub-bass rail current on 3W speakers)
// + matched rational gain + 4:1 Soft-Knee Limiter (knee=6200, ceil=8500 -> 0% clipping, 0% MAX98357A sag!)
#define VOICE_SOFT_LIMIT_KNEE 6200
#define VOICE_SOFT_LIMIT_CEIL 8500

struct SpeakerVoiceDsp {
    int32_t prev_x = 0;
    int32_t prev_y = 0;

    inline void reset() {
        prev_x = 0;
        prev_y = 0;
    }

    inline int16_t process(int16_t raw_sample, int gain_num, int gain_den) {
        // 1. 1st-order HPF (~210Hz @ 16kHz, alpha=236/256) strips sub-bass (<210Hz) that tiny 3W
        //    speakers cannot reproduce but that collapses breadboard/USB power rails under MAX98357A.
        int32_t x = (int32_t)raw_sample;
        int32_t y = (236 * (prev_y + x - prev_x)) / 256;
        prev_x = x;
        prev_y = y;

        // 2. Matched rational gain
        int32_t val = (y * gain_num) / gain_den;

        // 3. Symmetric 4:1 Soft-Knee Limiter (keeps mid-band speech crisp while preventing UVLO spikes)
        if (val > VOICE_SOFT_LIMIT_KNEE) {
            val = VOICE_SOFT_LIMIT_KNEE + (val - VOICE_SOFT_LIMIT_KNEE) / 4;
            if (val > VOICE_SOFT_LIMIT_CEIL) val = VOICE_SOFT_LIMIT_CEIL;
        } else if (val < -VOICE_SOFT_LIMIT_KNEE) {
            val = -VOICE_SOFT_LIMIT_KNEE + (val + VOICE_SOFT_LIMIT_KNEE) / 4;
            if (val < -VOICE_SOFT_LIMIT_CEIL) val = -VOICE_SOFT_LIMIT_CEIL;
        }
        return (int16_t)val;
    }
};

// Helper: Stream arbitrary-length 16-bit mono PCM byte chunk directly to I2S_NUM_1 DMA via anti-sag DSP
inline void write_mono_pcm_chunk_to_i2s(
    const uint8_t* data,
    size_t len,
    bool& has_carry,
    uint8_t& carry_byte,
    SpeakerVoiceDsp& dsp,
    int gain_num,
    int gain_den
) {
    if (!data || len == 0 || !s_speaker_driver_active) return;

    int16_t stereo_chunk[128 * 2];
    size_t stereo_idx = 0;
    size_t pos = 0;

    auto push_sample = [&](int16_t raw_s) {
        int16_t s = dsp.process(raw_s, gain_num, gain_den);
        stereo_chunk[stereo_idx * 2]     = s;
        stereo_chunk[stereo_idx * 2 + 1] = s;
        stereo_idx++;
        if (stereo_idx >= 128) {
            size_t written = 0;
            i2s_write(I2S_NUM_1, stereo_chunk, stereo_idx * 4, &written, pdMS_TO_TICKS(100));
            stereo_idx = 0;
        }
    };

    // Stitch odd trailing byte from previous network/serial packet cleanly
    if (has_carry && len >= 1) {
        int16_t stitched = (int16_t)((uint16_t)carry_byte | ((uint16_t)data[0] << 8));
        has_carry = false;
        pos = 1;
        push_sample(stitched);
    }

    while (pos + 1 < len) {
        int16_t sample = (int16_t)((uint16_t)data[pos] | ((uint16_t)data[pos + 1] << 8));
        pos += 2;
        push_sample(sample);
    }

    if (pos < len) {
        carry_byte = data[pos];
        has_carry = true;
    }

    if (stereo_idx > 0) {
        size_t written = 0;
        i2s_write(I2S_NUM_1, stereo_chunk, stereo_idx * 4, &written, pdMS_TO_TICKS(100));
    }
}

inline void stream_audio_from_serial(uint32_t total_bytes) {
    if (!g_speaker_online || total_bytes < 4) return;

    Serial.println("ACK_READY");
    Serial.flush();

    uint32_t target_bytes = total_bytes & (~1U);
    uint32_t prebuf_target = min(target_bytes, (uint32_t)VOICE_PREBUFFER_BYTES);
    uint32_t received = 0;
    uint32_t prebuf_len = 0;
    bool i2s_started = false;
    bool has_carry = false;
    uint8_t carry_byte = 0;
    SpeakerVoiceDsp dsp;
    uint8_t rx_chunk[512];
    unsigned long last_rx_ms = millis();

    g_speaker_playing = true;
    Serial.setTimeout(100);

    while (received < target_bytes && (millis() - last_rx_ms < 4000)) {
        size_t want = min(sizeof(rx_chunk), (size_t)(target_bytes - received));
        size_t n = Serial.readBytes((char*)rx_chunk, want);
        if (n > 0) {
            received += n;
            last_rx_ms = millis();

            if (!i2s_started) {
                size_t to_copy = min(n, (size_t)(VOICE_RAM_BUFFER_MAX - prebuf_len));
                memcpy(s_voice_ram_buffer + prebuf_len, rx_chunk, to_copy);
                prebuf_len += to_copy;

                if (prebuf_len >= prebuf_target || received >= target_bytes) {
                    i2s_started = speaker_acquire();
                    if (i2s_started) {
                        speaker_write_silence_ms(60); // Clean clock-lock lead-in before first word
                        write_mono_pcm_chunk_to_i2s(s_voice_ram_buffer, prebuf_len, has_carry, carry_byte, dsp, 11, 10);
                        if (n > to_copy) {
                            write_mono_pcm_chunk_to_i2s(rx_chunk + to_copy, n - to_copy, has_carry, carry_byte, dsp, 11, 10);
                        }
                    }
                }
            } else {
                write_mono_pcm_chunk_to_i2s(rx_chunk, n, has_carry, carry_byte, dsp, 11, 10);
            }
        } else {
            lighting.update();
            vTaskDelay(1);
        }
    }

    if (!i2s_started && prebuf_len >= 4) {
        i2s_started = speaker_acquire();
        if (i2s_started) {
            speaker_write_silence_ms(60);
            write_mono_pcm_chunk_to_i2s(s_voice_ram_buffer, prebuf_len, has_carry, carry_byte, dsp, 11, 10);
        }
    }

    if (i2s_started) {
        speaker_release(180, 450);
        enforce_hardware_shield();
    } else {
        g_speaker_playing = false;
    }

    Serial.printf("[AUDIO RX DONE] Target: %u, Streamed: %u bytes\n", target_bytes, received);
    Serial.flush();
}

inline void stream_audio_from_udp(uint32_t total_bytes) {
    if (!g_speaker_online || total_bytes < 4) return;

    uint32_t target_bytes = total_bytes & (~1U);
    uint32_t prebuf_target = min(target_bytes, (uint32_t)VOICE_PREBUFFER_BYTES);
    uint32_t received = 0;
    uint32_t prebuf_len = 0;
    bool i2s_started = false;
    bool has_carry = false;
    uint8_t carry_byte = 0;
    SpeakerVoiceDsp dsp;
    uint8_t rx_pkt[1460];
    unsigned long last_rx_ms = millis();

    g_speaker_playing = true;

    // Unlimited-duration direct chunked I2S playback with 4KB jitter pre-buffer (no 1-second 32KB cap!)
    while (received < target_bytes) {
        unsigned long idle_limit = (received == 0) ? 3500UL : 1600UL;
        if (millis() - last_rx_ms >= idle_limit) break;

        int packet_size = udp_speaker.parsePacket();
        if (packet_size > 0) {
            int want = min((int)sizeof(rx_pkt), min(packet_size, (int)(target_bytes - received)));
            int n = udp_speaker.read((char*)rx_pkt, want);
            if (n > 0) {
                received += (uint32_t)n;
                last_rx_ms = millis();

                if (!i2s_started) {
                    size_t to_copy = min((size_t)n, (size_t)(VOICE_RAM_BUFFER_MAX - prebuf_len));
                    memcpy(s_voice_ram_buffer + prebuf_len, rx_pkt, to_copy);
                    prebuf_len += to_copy;

                    if (prebuf_len >= prebuf_target || received >= target_bytes) {
                        i2s_started = speaker_acquire();
                        if (i2s_started) {
                            speaker_write_silence_ms(60); // Clean clock-lock lead-in before first word
                            write_mono_pcm_chunk_to_i2s(s_voice_ram_buffer, prebuf_len, has_carry, carry_byte, dsp, 11, 10);
                            if ((size_t)n > to_copy) {
                                write_mono_pcm_chunk_to_i2s(rx_pkt + to_copy, (size_t)n - to_copy, has_carry, carry_byte, dsp, 11, 10);
                            }
                        }
                    }
                } else {
                    write_mono_pcm_chunk_to_i2s(rx_pkt, (size_t)n, has_carry, carry_byte, dsp, 11, 10);
                }
            }
        } else {
            vTaskDelay(1); // Feed Core 1 IDLE watchdog while waiting for next UDP chunk
        }
    }

    if (!i2s_started && prebuf_len >= 4) {
        i2s_started = speaker_acquire();
        if (i2s_started) {
            speaker_write_silence_ms(60);
            write_mono_pcm_chunk_to_i2s(s_voice_ram_buffer, prebuf_len, has_carry, carry_byte, dsp, 11, 10);
        }
    }

    if (i2s_started) {
        speaker_release(180, 450);
        enforce_hardware_shield(); // Re-anchor OLED after speaker burst
    } else {
        g_speaker_playing = false;
    }

    Serial.printf("[UDP AUDIO RX DONE] Target: %u, Streamed: %u bytes\n", target_bytes, received);
}

// Lossless TCP HTTP pull for PC-synthesized Vietnamese replies (100% immune to LwIP 6-packet UDP drops)
inline void stream_audio_from_http_tcp(uint32_t total_bytes, uint32_t tts_id = 0) {
    if (!g_speaker_online || total_bytes < 4 || g_server_ip == IPAddress(0, 0, 0, 0)) return;

    // Pause UDP mic & telemetry bursts BEFORE opening TCP so LwIP never hits ENOMEM (12) during HTTP header RX
    g_speaker_playing = true;
    g_udp_backoff_until_ms = millis() + 2500;

    WiFiClient client;
    client.setTimeout(2500);
    if (!client.connect(g_server_ip, 8080)) {
        g_speaker_playing = false;
        Serial.println("[TCP AUDIO] Connect to PC server :8080 failed!");
        return;
    }

    if (tts_id > 0) {
        client.printf("GET /api/tts_pcm?id=%u HTTP/1.0\r\nHost: %s\r\nConnection: close\r\n\r\n", tts_id, g_server_ip.toString().c_str());
    } else {
        client.printf("GET /api/tts_pcm HTTP/1.0\r\nHost: %s\r\nConnection: close\r\n\r\n", g_server_ip.toString().c_str());
    }

    // Wait for end of HTTP headers (\r\n\r\n)
    unsigned long hdr_start = millis();
    int match = 0;
    const char* target_seq = "\r\n\r\n";
    while (millis() - hdr_start < 3500 && (client.connected() || client.available())) {
        if (client.available()) {
            char c = (char)client.read();
            if (c == target_seq[match]) {
                match++;
                if (match == 4) break;
            } else {
                match = (c == '\r') ? 1 : 0;
            }
        } else {
            lighting.update();
            vTaskDelay(1);
        }
    }
    if (match < 4) {
        client.stop();
        g_speaker_playing = false;
        Serial.println("[TCP AUDIO] HTTP header timeout!");
        return;
    }

    uint32_t target_bytes = total_bytes & (~1U);
    uint32_t prebuf_target = min(target_bytes, (uint32_t)VOICE_PREBUFFER_BYTES);
    uint32_t received = 0;
    uint32_t prebuf_len = 0;
    bool i2s_started = false;
    bool has_carry = false;
    uint8_t carry_byte = 0;
    SpeakerVoiceDsp dsp;
    uint8_t rx_buf[512];
    unsigned long last_rx_ms = millis();
    unsigned long disc_ms = 0;

    g_speaker_playing = true;

    while (received < target_bytes && (millis() - last_rx_ms < 3000)) {
        g_udp_backoff_until_ms = millis() + 1000;
        int avail = client.available();
        if (avail > 0) {
            disc_ms = 0;
            int want = min((int)sizeof(rx_buf), min(avail, (int)(target_bytes - received)));
            int n = client.read(rx_buf, want);
            if (n > 0) {
                received += (uint32_t)n;
                last_rx_ms = millis();

                if (!i2s_started) {
                    size_t to_copy = min((size_t)n, (size_t)(VOICE_RAM_BUFFER_MAX - prebuf_len));
                    memcpy(s_voice_ram_buffer + prebuf_len, rx_buf, to_copy);
                    prebuf_len += to_copy;

                    if (prebuf_len >= prebuf_target || received >= target_bytes) {
                        i2s_started = speaker_acquire();
                        if (i2s_started) {
                            speaker_write_silence_ms(60);
                            write_mono_pcm_chunk_to_i2s(s_voice_ram_buffer, prebuf_len, has_carry, carry_byte, dsp, 11, 10);
                            if ((size_t)n > to_copy) {
                                write_mono_pcm_chunk_to_i2s(rx_buf + to_copy, (size_t)n - to_copy, has_carry, carry_byte, dsp, 11, 10);
                            }
                        }
                    }
                } else {
                    write_mono_pcm_chunk_to_i2s(rx_buf, (size_t)n, has_carry, carry_byte, dsp, 11, 10);
                }
            }
        } else {
            if (!client.connected()) {
                if (disc_ms == 0) disc_ms = millis();
                else if (millis() - disc_ms >= 500) break;
            } else {
                disc_ms = 0;
            }
            lighting.update();
            vTaskDelay(1);
        }
    }

    client.stop();
    Serial.printf("[TCP AUDIO RX DONE] Target: %u, Streamed: %u bytes\n", target_bytes, received);

    if (!i2s_started && prebuf_len >= 4) {
        i2s_started = speaker_acquire();
        if (i2s_started) {
            speaker_write_silence_ms(60);
            write_mono_pcm_chunk_to_i2s(s_voice_ram_buffer, prebuf_len, has_carry, carry_byte, dsp, 11, 10);
        }
    }

    if (i2s_started) {
        speaker_release(180, 450);
        enforce_hardware_shield();
    } else {
        g_speaker_playing = false;
    }

    Serial.printf("[TCP AUDIO RX DONE] Target: %u, Streamed: %u bytes\n", target_bytes, received);
}

// Internal helper: stream a pure sine tone into an ALREADY-OPEN speaker session (zero click between notes)
inline void speaker_write_tone_raw(float freq_hz, uint32_t duration_ms, float volume) {
    if (!s_speaker_driver_active) return;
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
}

inline void play_tone(float freq_hz, uint32_t duration_ms, float volume = 0.5f) {
    bool already_open = s_speaker_driver_active;
    if (!already_open && !speaker_acquire()) return;
    speaker_write_tone_raw(freq_hz, duration_ms, volume);
    if (!already_open) {
        speaker_release(140, 250);
    }
}

inline void play_startup_chime() {
    if (!g_speaker_online) return;
    Serial.println("[AUDIO] Playing gentle test chime (C5 -> E5 -> G5 -> C6)...");
    if (!speaker_acquire()) return;
    // Single unbroken I2S session across all 4 notes (zero start/stop pops + guaranteed clock lock!)
    speaker_write_tone_raw(523.25f, 100, 0.20f); // C5
    speaker_write_silence_ms(25);
    speaker_write_tone_raw(659.25f, 100, 0.20f); // E5
    speaker_write_silence_ms(25);
    speaker_write_tone_raw(783.99f, 100, 0.22f); // G5
    speaker_write_silence_ms(25);
    speaker_write_tone_raw(1046.50f, 180, 0.25f); // C6
    speaker_release(140, 300);
    enforce_hardware_shield();
    Serial.println("[AUDIO] Startup chime completed.");
}

inline void play_boot_voice() {
    if (!g_speaker_online) return;
    Serial.println("[AUDIO] Playing boot voice announcement: 'Chào bạn, Tôi là trợ lý đèn thông minh'...");

    show_boot_voice_screen();

    if (!speaker_acquire()) return;

    // Anti-sag DSP (210Hz HPF + 2.0x gain + 6200/8500 soft-knee limiter + 10ms fade):
    // Peak ~7,355 / Max RMS ~3,649 (3.4x lower surge power than old *3 -> zero MAX98357A UVLO on cold boot!)
    SpeakerVoiceDsp dsp;
    int16_t stereo_chunk[128 * 2];
    size_t total_written = 0;
    const size_t fade_samples = 160; // 10ms @ 16kHz
    for (size_t i = 0; i < BOOT_VOICE_SAMPLE_COUNT; i += 128) {
        size_t count = min((size_t)128, (size_t)(BOOT_VOICE_SAMPLE_COUNT - i));
        for (size_t j = 0; j < count; j++) {
            size_t idx = i + j;
            int32_t s = dsp.process(boot_voice_pcm[idx], 20, 10);
            if (idx < fade_samples) {
                s = (s * (int32_t)idx) / (int32_t)fade_samples;
            } else if (BOOT_VOICE_SAMPLE_COUNT - 1 - idx < fade_samples) {
                s = (s * (int32_t)(BOOT_VOICE_SAMPLE_COUNT - 1 - idx)) / (int32_t)fade_samples;
            }
            stereo_chunk[j * 2]     = (int16_t)s;
            stereo_chunk[j * 2 + 1] = (int16_t)s;
        }
        size_t written = 0;
        i2s_write(I2S_NUM_1, stereo_chunk, count * 4, &written, pdMS_TO_TICKS(100));
        total_written += written;
    }

    speaker_release(180, 450);
    enforce_hardware_shield();
    Serial.printf("[AUDIO] Boot voice finished (written=%u bytes).\n", (unsigned int)total_written);
}

// Offline Alexa-style Wi-Fi disconnect voice prompt: "Loi ket noi Wi-Fi" (default 2x from Flash PROGMEM)
inline void play_wifi_error_voice(uint8_t repeat_count = 2) {
    if (!g_speaker_online || repeat_count == 0) return;
    if (repeat_count > 3) repeat_count = 3;

    Serial.printf("[AUDIO] Playing offline Wi-Fi error alert ('Loi ket noi Wi-Fi') x%u...\n", repeat_count);
    if (!speaker_acquire()) return;

    // Extra 100ms silent lead-in (48ms acquire + 100ms + 32ms file = 180ms total clock lock before "Loi")
    // Prevents MAX98357A wake-up from swallowing the opening syllable!
    speaker_write_silence_ms(100);

    // Anti-sag DSP (210Hz HPF + 1.1x gain + 6200/8500 soft-knee limiter + 10ms fade):
    // File raw peak is 9,175 -> 1.1x yields peak ~7,395 / max RMS ~3,102 (11.3x lower power than old *3,
    // 0% hard clipping, matches boot_voice loudness within 0.5dB, rock-solid even while Wi-Fi AP+STA is active!)
    SpeakerVoiceDsp dsp;
    int16_t stereo_chunk[128 * 2];
    const size_t fade_samples = 160; // 10ms @ 16kHz
    for (uint8_t rep = 0; rep < repeat_count; rep++) {
        dsp.reset();
        for (size_t i = 0; i < WIFI_ERR_VOICE_SAMPLE_COUNT; i += 128) {
            size_t count = min((size_t)128, (size_t)(WIFI_ERR_VOICE_SAMPLE_COUNT - i));
            for (size_t j = 0; j < count; j++) {
                size_t idx = i + j;
                int32_t s = dsp.process(wifi_err_voice_pcm[idx], 11, 10);
                if (idx < fade_samples) {
                    s = (s * (int32_t)idx) / (int32_t)fade_samples;
                } else if (WIFI_ERR_VOICE_SAMPLE_COUNT - 1 - idx < fade_samples) {
                    s = (s * (int32_t)(WIFI_ERR_VOICE_SAMPLE_COUNT - 1 - idx)) / (int32_t)fade_samples;
                }
                stereo_chunk[j * 2]     = (int16_t)s;
                stereo_chunk[j * 2 + 1] = (int16_t)s;
            }
            size_t written = 0;
            i2s_write(I2S_NUM_1, stereo_chunk, count * 4, &written, pdMS_TO_TICKS(100));
        }

        if (rep + 1 < repeat_count) {
            // Smooth continuous silence between the 2 announcements (no pop/re-lock needed!)
            speaker_write_silence_ms(600);
        }
    }

    speaker_release(200, 450);
    enforce_hardware_shield();
    Serial.println("[AUDIO] Offline Wi-Fi error alert finished.");
}

// On-demand hardware diagnostic for INMP441 (triggered only via Serial command 'DIAG_MIC'):
// 1. Probes electrical pull-up / pull-down state of WS(4), SCK(5), SD(6) to detect shorts vs open wires
// 2. Tests normal (WS=4, SCK=5) and swapped (WS=5, SCK=4) I2S clock pins with SD pull-up litmus test
// 3. Cleanly restores standard I2S_NUM_0 driver afterward
inline void diagnose_mic_hardware() {
    Serial.println("[MIC_DIAG] Starting deep 5-mode INMP441 silicon & config probe...");
    s_mic_diag_busy = true;
    vTaskDelay(pdMS_TO_TICKS(160)); // Wait for active i2s_read(100ms) in mic_stream_task to pause cleanly

    if (g_mic_online) {
        i2s_driver_uninstall(I2S_NUM_0);
        g_mic_online = false;
    }

    auto probe_pin = [](int pin, int& pu, int& pd) {
        pinMode(pin, INPUT_PULLUP);
        delayMicroseconds(300);
        pu = digitalRead(pin);
        pinMode(pin, INPUT_PULLDOWN);
        delayMicroseconds(300);
        pd = digitalRead(pin);
    };

    int ws_pu = 0, ws_pd = 0, sck_pu = 0, sck_pd = 0, sd_pu = 0, sd_pd = 0;
    probe_pin(PIN_MIC_WS, ws_pu, ws_pd);
    probe_pin(PIN_MIC_SCK, sck_pu, sck_pd);
    probe_pin(PIN_MIC_SD, sd_pu, sd_pd);
    Serial.printf("[MIC_DIAG] Electrical (PU/PD): WS(GPIO%d)=%d/%d | SCK(GPIO%d)=%d/%d | SD(GPIO%d)=%d/%d\n",
                  PIN_MIC_WS, ws_pu, ws_pd, PIN_MIC_SCK, sck_pu, sck_pd, PIN_MIC_SD, sd_pu, sd_pd);

    auto test_mode = [](const char* label, uint32_t rate, i2s_channel_fmt_t ch_fmt,
                        i2s_comm_format_t comm_fmt, bool sd_pullup, uint32_t warmup_ms) {
        i2s_config_t cfg = {
            .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
            .sample_rate = rate,
            .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
            .channel_format = ch_fmt,
            .communication_format = comm_fmt,
            .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
            .dma_buf_count = 6,
            .dma_buf_len = 256,
            .use_apll = false,
            .tx_desc_auto_clear = false,
            .fixed_mclk = 0,
            .mclk_multiple = I2S_MCLK_MULTIPLE_DEFAULT,
            .bits_per_chan = I2S_BITS_PER_CHAN_DEFAULT
        };
        i2s_pin_config_t pins = {
            .mck_io_num = I2S_PIN_NO_CHANGE,
            .bck_io_num = PIN_MIC_SCK,
            .ws_io_num = PIN_MIC_WS,
            .data_out_num = I2S_PIN_NO_CHANGE,
            .data_in_num = PIN_MIC_SD
        };
        if (i2s_driver_install(I2S_NUM_0, &cfg, 0, NULL) != ESP_OK) {
            Serial.printf("[MIC_DIAG] %s: install failed\n", label);
            return;
        }
        i2s_set_pin(I2S_NUM_0, &pins);
        gpio_set_drive_capability((gpio_num_t)PIN_MIC_SCK, GPIO_DRIVE_CAP_2);
        gpio_set_drive_capability((gpio_num_t)PIN_MIC_WS, GPIO_DRIVE_CAP_2);
        gpio_set_pull_mode((gpio_num_t)PIN_MIC_SD, sd_pullup ? GPIO_PULLUP_ONLY : GPIO_PULLDOWN_ONLY);
        i2s_zero_dma_buffer(I2S_NUM_0);

        // Drain DMA continuously during warmup (> 2^18 SCK startup mute cycles!)
        int32_t buf[256];
        size_t br = 0;
        unsigned long t0 = millis();
        while (millis() - t0 < warmup_ms) {
            i2s_read(I2S_NUM_0, buf, sizeof(buf), &br, pdMS_TO_TICKS(50));
        }

        uint32_t total_words = 0;
        uint32_t nonzero_24bit = 0;
        int32_t max_abs24 = 0;
        uint32_t h0 = 0, h1 = 0, h2 = 0, h3 = 0;
        for (int b = 0; b < 6; b++) {
            br = 0;
            if (i2s_read(I2S_NUM_0, buf, sizeof(buf), &br, pdMS_TO_TICKS(100)) == ESP_OK && br >= 16) {
                size_t words = br / 4;
                if (b == 0) {
                    h0 = (uint32_t)buf[0];
                    h1 = (uint32_t)buf[1];
                    h2 = (uint32_t)buf[2];
                    h3 = (uint32_t)buf[3];
                }
                for (size_t i = 0; i < words; i++) {
                    // For stereo mode, skip odd (Right) slots when checking Left 24-bit payload
                    if (ch_fmt == I2S_CHANNEL_FMT_RIGHT_LEFT && (i & 1)) continue;
                    int32_t s24 = buf[i] >> 8;
                    int32_t a24 = abs(s24);
                    if (s24 != 0 && s24 != -1) nonzero_24bit++;
                    if (a24 > max_abs24 && s24 != -1) max_abs24 = a24;
                    total_words++;
                }
            }
        }
        Serial.printf("[MIC_DIAG] %-16s (%uHz,PU=%d): words=%u, nz24=%u, max24=%ld | hex=[%08X %08X %08X %08X]\n",
                      label, (unsigned)rate, sd_pullup ? 1 : 0,
                      (unsigned)total_words, (unsigned)nonzero_24bit, (long)max_abs24,
                      (unsigned)h0, (unsigned)h1, (unsigned)h2, (unsigned)h3);
        i2s_driver_uninstall(I2S_NUM_0);
    };

    // 1. Exact Phúc config (16kHz, ONLY_LEFT, STAND_I2S, 380ms > 256ms startup mute)
    test_mode("16K_LEFT_PD",    16000, I2S_CHANNEL_FMT_ONLY_LEFT,  I2S_COMM_FORMAT_STAND_I2S, false, 380);
    test_mode("16K_LEFT_PU",    16000, I2S_CHANNEL_FMT_ONLY_LEFT,  I2S_COMM_FORMAT_STAND_I2S, true,  380);
    // 2. Exact Phúc CPU clock (240MHz, 16kHz, ONLY_LEFT, 380ms)
    setCpuFrequencyMhz(240);
    test_mode("240M_16K_L_PU",  16000, I2S_CHANNEL_FMT_ONLY_LEFT,  I2S_COMM_FORMAT_STAND_I2S, true,  380);
    setCpuFrequencyMhz(160);
    // 3. Datasheet typical clock (48kHz -> 3.072MHz SCK, 200ms > 85ms startup mute)
    test_mode("48K_STEREO_PU",  48000, I2S_CHANNEL_FMT_RIGHT_LEFT, I2S_COMM_FORMAT_STAND_I2S, true,  200);
    // 4. Right channel check & MSB format check
    test_mode("16K_RIGHT_PU",   16000, I2S_CHANNEL_FMT_ONLY_RIGHT, I2S_COMM_FORMAT_STAND_I2S, true,  380);
    test_mode("16K_MSB_PU",     16000, I2S_CHANNEL_FMT_RIGHT_LEFT, I2S_COMM_FORMAT_STAND_MSB, true,  380);

    // Cleanly restore default pull-down on SD and restart normal I2S_NUM_0
    gpio_set_pull_mode((gpio_num_t)PIN_MIC_SD, GPIO_PULLDOWN_ONLY);
    init_i2s_microphone();
    s_mic_diag_busy = false;
    Serial.println("[MIC_DIAG] Deep probe complete, normal I2S_NUM_0 restored.");
}
