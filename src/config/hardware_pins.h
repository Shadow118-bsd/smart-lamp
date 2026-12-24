#pragma once
#include <Arduino.h>
#include "../sensors_manager.h"
#include "../lighting_manager.h"

/*
 * ======================================================================================
 *   SMART DESK LAMP — HARDWARE CONFIGURATION & PIN ASSIGNMENTS
 *   (Strictly locked in accordance with AGENTS.md & project specifications)
 * ======================================================================================
 */

// I2C Bus Pins (Shared: BME280, VL53L0X, SSD1306, BH1750, INA219)
#ifndef PIN_I2C_SDA
#define PIN_I2C_SDA         8
#endif

#ifndef PIN_I2C_SCL
#define PIN_I2C_SCL         9
#endif

#define I2C_CLOCK_SPEED     100000 // 100kHz standard robust I2C
#define I2C_TIMEOUT_MS      100    // Hardware timeout to prevent bus lockup

// MAX98357A I2S Audio Amplifier Pins (I2S_NUM_1)
#define PIN_I2S_BCLK        10
#define PIN_I2S_LRC         11
#define PIN_I2S_DIN         12

// INMP441 I2S Microphone Pins (I2S_NUM_0)
#define PIN_MIC_WS          4
#define PIN_MIC_SCK         5
#define PIN_MIC_SD          6

// PIR Motion Sensor (Digital Input)
#ifndef PIN_PIR_OUT
#define PIN_PIR_OUT         7
#endif

// Rotary Encoder Pins (KY-040)
#ifndef PIN_ROTARY_CLK
#define PIN_ROTARY_CLK      2
#endif

#ifndef PIN_ROTARY_DT
#define PIN_ROTARY_DT       3
#endif

#ifndef PIN_ROTARY_SW
#define PIN_ROTARY_SW       43 // Hardware TX pin on ESP32-S3 SuperMini
#endif

// Dual-Color LED Strip PWM (via LR7843 MOSFET Modules)
#ifndef PIN_LED_WARM
#define PIN_LED_WARM        13 // MOSFET #1 (Vàng Ấm)
#endif

#ifndef PIN_LED_COOL
#define PIN_LED_COOL        1  // MOSFET #2 (Trắng Lạnh)
#endif

#ifndef PWM_FREQ
#define PWM_FREQ            20000
#endif

#ifndef PWM_RES
#define PWM_RES             10
#endif

#ifndef PWM_MAX_DUTY
#define PWM_MAX_DUTY        1023
#endif

#ifndef PWM_CH_WARM
#define PWM_CH_WARM         2
#endif

#ifndef PWM_CH_COOL
#define PWM_CH_COOL         3
#endif

// OLED Display SSD1306 I2C (128x64)
#define SCREEN_WIDTH        128
#define SCREEN_HEIGHT       64
#define OLED_RESET          -1
#define OLED_I2C_ADDR       0x3C
#define OLED_I2C_ADDR_ALT   0x3D

// UDP Network Ports
#define UDP_AUDIO_PORT      12345
#define UDP_TELEMETRY_PORT  12346
#define UDP_SPEAKER_PORT    12347
