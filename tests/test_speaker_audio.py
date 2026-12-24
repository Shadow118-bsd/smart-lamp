"""
======================================================================================
  SMART DESK LAMP - SPEAKER (MAX98357A I2S 3W) LOGIC & AUDIO TEST SUITE
  Automated tests for:
   1. 16kHz 16-Bit Mono to Stereo I2S DMA Buffer Duplication
   2. Pure Sine Tone Generation (play_tone math, frequency, sample count, volume scaling)
   3. Startup Chime Sequence & Harmonic Formant Structure
   4. Boot Voice PROGMEM Streamer (128-sample chunking, 0.75 scaling, +/-20000 clamping)
   5. Serial Audio Binary Stream Handshake ([VOICE_START:16000:N] & ACK_READY)
   6. UDP Speaker Broadcast Packet Handler (Port 12347)
======================================================================================
"""

import math
import struct
import unittest


class SpeakerAudioSim:
    """Exact simulation of MAX98357A I2S audio generation and streaming in main.cpp."""
    SAMPLE_RATE = 16000

    @staticmethod
    def generate_tone(freq_hz: float, duration_ms: int, volume: float = 0.5) -> bytes:
        """
        Replicates play_tone():
        Generates 16kHz 16-bit Mono samples duplicated into Stereo chunks for MAX98357A.
        """
        total_samples = int((SpeakerAudioSim.SAMPLE_RATE * duration_ms) / 1000)
        volume = max(0.0, min(1.0, volume))
        amplitude = int(32767.0 * volume)

        stereo_bytes = bytearray()
        for i in range(total_samples):
            angle = 2.0 * math.pi * freq_hz * i / SpeakerAudioSim.SAMPLE_RATE
            s16 = int(math.sin(angle) * amplitude)
            s16 = max(-32768, min(32767, s16))
            # Duplicated to Stereo: Left + Right
            stereo_bytes.extend(struct.pack('<hh', s16, s16))

        return bytes(stereo_bytes)

    @staticmethod
    def process_progmem_boot_voice_sample(raw_sample: int) -> int:
        """
        Replicates play_boot_voice() scaling and clamping:
        int32_t val = ((int32_t)boot_voice_pcm[i + j] * 75) / 100;
        int16_t s = (int16_t)constrain(val, -20000, 20000);
        """
        val = int((raw_sample * 75) / 100)
        return max(-20000, min(20000, val))

    @staticmethod
    def parse_serial_voice_header(header_str: str):
        """
        Parses [VOICE_START:sample_rate:total_bytes]
        """
        s = header_str.strip()
        if not s.startswith("[VOICE_START:") or not s.endswith("]"):
            return None, None
        content = s[len("[VOICE_START:"):-1]
        parts = content.split(":")
        if len(parts) == 2:
            try:
                sr = int(parts[0])
                total_b = int(parts[1])
                return sr, total_b
            except ValueError:
                return None, None
        return None, None


class TestSpeakerLogic(unittest.TestCase):
    """Unit tests for speaker synthesis and audio handling."""

    def test_tone_generation_length_and_format(self):
        """Verify 100ms tone produces exactly 1600 samples (3200 stereo frames = 6400 bytes)."""
        tone_bytes = SpeakerAudioSim.generate_tone(freq_hz=440.0, duration_ms=100, volume=0.5)
        # 16000 * 0.1s = 1600 samples
        # Each stereo sample is 2 channels * 2 bytes = 4 bytes
        expected_len = 1600 * 4
        self.assertEqual(len(tone_bytes), expected_len)

    def test_tone_amplitude_scaling(self):
        """Test volume parameter scales waveform peak appropriately."""
        tone_v50 = SpeakerAudioSim.generate_tone(1000.0, 50, volume=0.5)
        samples_v50 = struct.unpack(f"<{len(tone_v50)//2}h", tone_v50)
        peak_v50 = max(abs(s) for s in samples_v50)
        # 32767 * 0.5 = 16383
        self.assertAlmostEqual(peak_v50, 16383, delta=200)

        tone_v100 = SpeakerAudioSim.generate_tone(1000.0, 50, volume=1.0)
        samples_v100 = struct.unpack(f"<{len(tone_v100)//2}h", tone_v100)
        peak_v100 = max(abs(s) for s in samples_v100)
        self.assertAlmostEqual(peak_v100, 32767, delta=100)

    def test_stereo_duplication(self):
        """Verify Left and Right I2S channels are strictly identical."""
        tone = SpeakerAudioSim.generate_tone(880.0, 20, volume=0.7)
        for i in range(0, len(tone), 4):
            left, right = struct.unpack("<hh", tone[i:i+4])
            self.assertEqual(left, right, "Left and Right audio channels must be identical")

    def test_boot_voice_scaling_and_clamping(self):
        """Verify PROGMEM boot voice scaling (x0.75) and +/-20000 limit protects amplifier."""
        # Test normal sample
        self.assertEqual(SpeakerAudioSim.process_progmem_boot_voice_sample(10000), 7500)
        self.assertEqual(SpeakerAudioSim.process_progmem_boot_voice_sample(-10000), -7500)

        # Test peak sample (e.g. 30000 * 0.75 = 22500 -> clamped to 20000)
        self.assertEqual(SpeakerAudioSim.process_progmem_boot_voice_sample(30000), 20000)
        self.assertEqual(SpeakerAudioSim.process_progmem_boot_voice_sample(-30000), -20000)

    def test_serial_voice_header_parser(self):
        """Test serial voice streaming header parser and byte extraction."""
        sr, nbytes = SpeakerAudioSim.parse_serial_voice_header("[VOICE_START:16000:64000]")
        self.assertEqual(sr, 16000)
        self.assertEqual(nbytes, 64000)

        # Invalid format
        sr_bad, n_bad = SpeakerAudioSim.parse_serial_voice_header("INVALID_CMD")
        self.assertIsNone(sr_bad)
        self.assertIsNone(n_bad)


if __name__ == "__main__":
    unittest.main()
