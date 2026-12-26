#pragma once
#include <Arduino.h>
#include <CallMeKohi-project-1_inferencing.h>
#include "../lighting_manager.h"

extern LightingManager lighting;
extern volatile bool g_mic_voice_active;
extern volatile int16_t g_mic_last_peak;
extern volatile bool g_speaker_playing;
extern volatile unsigned long g_mic_mute_until_ms;
inline void play_tone(float freq_hz, uint32_t duration_ms, float volume);
inline void enforce_hardware_shield();

// 1.25s @ 16kHz ring buffer (20,000 * 2B = 40,000 bytes) fed continuously by mic_stream_task
static int16_t s_tinyml_ring[EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE] = {0};
static volatile size_t s_tinyml_wr_idx = 0;
static volatile bool s_tinyml_ready = false;
static unsigned long s_tinyml_last_trigger_ms = 0;
static unsigned long s_tinyml_voice_onset_ms = 0;
static unsigned long s_tinyml_last_hit_ms = 0;
static uint8_t s_tinyml_active_hits = 0;
static bool s_tinyml_in_utterance = false;

inline void tinyml_feed_samples(const int16_t* samples, size_t count) {
    if (!samples || count == 0) return;
    size_t idx = s_tinyml_wr_idx;
    for (size_t i = 0; i < count; i++) {
        s_tinyml_ring[idx] = samples[i];
        idx++;
        if (idx >= EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE) {
            idx = 0;
            s_tinyml_ready = true;
        }
    }
    s_tinyml_wr_idx = idx;
}

static int tinyml_get_signal_data(size_t offset, size_t length, float* out_ptr) {
    size_t start = (s_tinyml_wr_idx + offset) % EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE;
    for (size_t i = 0; i < length; i++) {
        size_t pos = (start + i) % EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE;
        out_ptr[i] = (float)s_tinyml_ring[pos];
    }
    return 0;
}

inline void tinyml_try_recognize(bool offline_mode_active) {
    if (!offline_mode_active || !s_tinyml_ready || g_speaker_playing) {
        s_tinyml_in_utterance = false;
        return;
    }

    unsigned long now = millis();
    if (now < g_mic_mute_until_ms || (now - s_tinyml_last_trigger_ms < 1200UL)) {
        return;
    }

    // Require clear speech peak (>= 750) AND sustained voiced hits (rejects brief snack-bag/click crackles!)
    if (g_mic_voice_active && g_mic_last_peak >= 750) {
        if (!s_tinyml_in_utterance) {
            s_tinyml_in_utterance = true;
            s_tinyml_voice_onset_ms = now;
            s_tinyml_active_hits = 1;
            s_tinyml_last_hit_ms = now;
        } else if (now - s_tinyml_last_hit_ms >= 35UL) {
            if (s_tinyml_active_hits < 255) s_tinyml_active_hits++;
            s_tinyml_last_hit_ms = now;
        }
        // Wait ~750ms after voice onset so the command is cleanly centered in the 1.25s ring
        if (now - s_tinyml_voice_onset_ms < 750UL) {
            return;
        }
    } else {
        if (!s_tinyml_in_utterance) return;
        if (now - s_tinyml_voice_onset_ms < 750UL) return;
    }

    bool sustained_speech = (s_tinyml_active_hits >= 5);
    s_tinyml_in_utterance = false;
    s_tinyml_active_hits = 0;
    if (!sustained_speech) {
        return;
    }

    ei::signal_t signal;
    signal.total_length = EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE;
    signal.get_data = &tinyml_get_signal_data;

    ei_impulse_result_t result = {0};
    EI_IMPULSE_ERROR err = run_classifier(&signal, &result, false);
    if (err != EI_IMPULSE_OK) {
        Serial.printf("[TINYML] Classifier error: %d\n", err);
        s_tinyml_last_trigger_ms = now - 800UL;
        return;
    }

    const char* best_label = "unknown";
    float best_val = 0.0f;
    float second_val = 0.0f;
    for (size_t i = 0; i < EI_CLASSIFIER_LABEL_COUNT; i++) {
        float v = result.classification[i].value;
        if (v > best_val) {
            second_val = best_val;
            best_val = v;
            best_label = result.classification[i].label;
        } else if (v > second_val) {
            second_val = v;
        }
    }

    Serial.printf("[TINYML] Top='%s' (%.2f, 2nd=%.2f)\n", best_label, best_val, second_val);

    // High confidence threshold (>= 0.78) + clear margin (>= 0.40) prevents false triggers from crinkles/noise
    if (best_val < 0.78f || (best_val - second_val < 0.40f) || strcmp(best_label, "noise") == 0 || strcmp(best_label, "unknown") == 0) {
        s_tinyml_last_trigger_ms = now - 800UL;
        return;
    }

    s_tinyml_last_trigger_ms = now;

    int cur_br = lighting.getBrightness();
    int cur_cct = lighting.getCct();
    int cur_md = lighting.getMode();

    if (strcmp(best_label, "bat_den") == 0) {
        int br = (cur_br > 0) ? cur_br : 80;
        lighting.setLampState(1, br, cur_cct, cur_md, false);
    } else if (strcmp(best_label, "tat_den") == 0) {
        lighting.setLampState(0, 0, cur_cct, cur_md, false);
    } else if (strcmp(best_label, "hoc_bai") == 0) {
        lighting.setLampState(1, 80, 5000, 0, false);
    } else if (strcmp(best_label, "doc_sach") == 0) {
        lighting.setLampState(1, 70, 4000, 1, false);
    } else if (strcmp(best_label, "tang_sang") == 0) {
        int br = min(100, max(20, cur_br + 20));
        lighting.setLampState(1, br, cur_cct, cur_md, false);
    } else if (strcmp(best_label, "giam_sang") == 0) {
        int br = max(10, cur_br - 20);
        lighting.setLampState(1, br, cur_cct, cur_md, false);
    }

    // Clear audio ring immediately so the previous command/beep never bleeds into the next utterance!
    memset(s_tinyml_ring, 0, sizeof(s_tinyml_ring));
    s_tinyml_wr_idx = 0;

    g_mic_mute_until_ms = millis() + 350UL;
    play_tone(880.0f, 70, 0.06f);
    enforce_hardware_shield();
}
