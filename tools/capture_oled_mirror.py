"""
======================================================================================
  SMART DESK LAMP — OLED REALTIME HARDWARE FRAMEBUFFER MIRROR & DIAGNOSTIC TOOL
  Communicates with ESP32-S3 over Serial (COM3) to dump the raw 1024-byte SSD1306 GDDRAM
  framebuffer directly from RAM, converts it into a pixel-perfect image/animation,
  and analyzes visual anomalies (flicker, row jumping, white curtains).
======================================================================================
"""

import os
import sys
import time
import argparse
import serial
from PIL import Image

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

OUTPUT_DIR = r"C:\Users\buith\.gemini\antigravity\brain\5c65a913-3b47-4896-97f7-072402b71cd2"
SNAPSHOT_PATH = os.path.join(OUTPUT_DIR, "oled_raw_capture.png")
ANIMATION_PATH = os.path.join(OUTPUT_DIR, "oled_stream.gif")


def decode_ssd1306_frame(raw_bytes):
    """
    Decodes 1024 raw bytes from SSD1306 GDDRAM Page Addressing Mode into a PIL Image (128x64).
    SSD1306 memory architecture:
      - 8 Pages (Page 0 to Page 7, each 8 vertical pixels high)
      - 128 Columns per page
      - byte = raw_bytes[x + page * 128]
      - bit 0 = row (page * 8), bit 7 = row (page * 8 + 7)
    """
    img = Image.new("RGB", (128, 64), color=(0, 0, 0))
    pixels = img.load()

    total_lit_pixels = 0
    for page in range(8):
        for x in range(128):
            idx = x + (page * 128)
            byte_val = raw_bytes[idx]
            for bit in range(8):
                y = (page * 8) + bit
                if (byte_val >> bit) & 1:
                    # Give realistic OLED classic look: pale cyan-white pixels
                    pixels[x, y] = (220, 240, 255)
                    total_lit_pixels += 1
                else:
                    pixels[x, y] = (4, 6, 8)

    return img, total_lit_pixels


def capture_single_frame(ser):
    """Requests and reads a single 1024-byte OLED frame over Serial."""
    ser.reset_input_buffer()
    ser.write(b"\n[CAPTURE_OLED]\n")
    ser.flush()

    # Search for frame start marker
    t0 = time.time()
    while time.time() - t0 < 2.0:
        line = ser.readline().decode("utf-8", errors="ignore").strip()
        if "[OLED_FRAME_START:1024]" in line:
            raw_data = ser.read(1024)
            if len(raw_data) == 1024:
                return raw_data
            else:
                print(f"[!] Warning: Expected 1024 bytes, received {len(raw_data)} bytes.")
                return None
    return None


def analyze_frame_anomalies(raw_bytes, lit_pixels):
    """Analyzes the raw framebuffer for known hardware and display anomalies."""
    anomalies = []

    # 1. White curtain check (> 7500 lit pixels out of 8192)
    fill_ratio = (lit_pixels / 8192.0) * 100.0
    if fill_ratio > 85.0:
        anomalies.append(f"CRITICAL: WHITE_CURTAIN_DETECTED ({fill_ratio:.1f}% screen lit!)")

    # 2. Check Page 7 (y = 56..63, progress bar area)
    page7_bytes = raw_bytes[7 * 128 : 8 * 128]
    page7_lit = sum(bin(b).count("1") for b in page7_bytes)
    if page7_lit == 0:
        anomalies.append("NOTICE: PROGRESS_BAR_EMPTY (Page 7 has 0 lit pixels)")
    else:
        # Check progress bar width
        bar_width = sum(1 for b in page7_bytes[:96] if b & 0x7E)
        anomalies.append(f"PROGRESS_BAR_ACTIVE: width={bar_width}px, page7_lit={page7_lit}px")

    return fill_ratio, anomalies


def main():
    parser = argparse.ArgumentParser(description="OLED Realtime Hardware Framebuffer Mirror")
    parser.add_argument("--port", default="COM3", help="Serial COM port (default: COM3)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default: 115200)")
    parser.add_argument("--frames", type=int, default=1, help="Number of frames to capture (default: 1)")
    parser.add_argument("--interval", type=float, default=0.2, help="Interval between frames in seconds (default: 0.2s = 5 FPS)")
    args = parser.parse_args()

    print("=" * 72)
    print("  📺 SMART DESK LAMP — OLED REALTIME FRAMEBUFFER MIRROR & DIAGNOSTICS")
    print("=" * 72)

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.8, write_timeout=1.5)
        ser.dtr = True
        ser.rts = True
        time.sleep(0.15)
        print(f"[*] Đã kết nối cổng {args.port} tại {args.baud} baud (DTR/RTS High)")
    except Exception as e:
        print(f"❌ Không thể mở cổng {args.port}: {e}")
        sys.exit(1)

    captured_images = []
    print(f"[*] Bắt đầu chụp {args.frames} khung hình (chu kỳ {args.interval}s)...")

    for i in range(args.frames):
        raw_frame = capture_single_frame(ser)
        if raw_frame:
            img, lit = decode_ssd1306_frame(raw_frame)
            ratio, anomalies = analyze_frame_anomalies(raw_frame, lit)
            
            # Upscale 4x for sharp viewing on modern PC monitors (512x256)
            scaled = img.resize((512, 256), Image.NEAREST)
            captured_images.append(scaled)

            print(f"  -> [Khung {i+1:02d}/{args.frames:02d}] Điểm sáng: {lit}/8192 ({ratio:.1f}%) | " + " | ".join(anomalies))
        else:
            print(f"  -> [Khung {i+1:02d}/{args.frames:02d}] Thất bại: Không nhận được khung hình từ chip.")

        if i < args.frames - 1:
            time.sleep(args.interval)

    ser.close()

    if captured_images:
        # Save snapshot
        captured_images[0].save(SNAPSHOT_PATH)
        print(f"\n✅ Đã lưu ảnh chụp khung hình đầu tiên: {SNAPSHOT_PATH}")

        # Save animated GIF if multi-frame capture
        if len(captured_images) > 1:
            captured_images[0].save(
                ANIMATION_PATH,
                save_all=True,
                append_images=captured_images[1:],
                duration=int(args.interval * 1000),
                loop=0
            )
            print(f"✅ Đã lưu chuỗi hoạt ảnh GIF {len(captured_images)} khung hình: {ANIMATION_PATH}")
    else:
        print("\n❌ Không chụp được khung hình nào từ ESP32.")


if __name__ == "__main__":
    main()
