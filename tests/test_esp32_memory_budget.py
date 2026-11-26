"""
======================================================================================
  SMART DESK LAMP — ESP32-S3 SUPERMINI MEMORY & FLASH BUDGET GUARD SUITE
  Đảm bảo firmware sau mỗi lần chỉnh sửa / thêm tính năng LUÔN nằm trong ngưỡng an toàn
  của ESP32-S3 SuperMini (4MB Flash, 320KB DRAM nội, KHÔNG có PSRAM):
    1. Cấu hình platformio.ini chuẩn 4MB Flash / dio / no_ota.csv
    2. Dữ liệu lớn (âm thanh khởi động, giao diện Web HTML) nằm trên Flash (PROGMEM), không tốn RAM
    3. Bộ đệm tĩnh RAM (VOICE_RAM_BUFFER_MAX) và Stack FreeRTOS không làm cạn Heap
    4. Dung lượng Flash thực tế của firmware.bin < 85% phân vùng app0 (2.0MB)
    5. Dung lượng Static DRAM thực tế của firmware.elf < 60% tổng 320KB (chừa >= 130KB Heap cho Wi-Fi/Web)
======================================================================================
"""

import os
import re
import struct
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
PLATFORMIO_INI = os.path.join(ROOT_DIR, "platformio.ini")

# Thông số phần cứng ESP32-S3 SuperMini (no_ota.csv)
ESP32S3_DRAM_TOTAL_BYTES = 327680      # 320 KB static DRAM usable
ESP32S3_APP0_FLASH_BYTES = 2097152     # 0x200000 = 2.0 MB trong no_ota.csv

# Ngưỡng cảnh báo an toàn (để lại đủ Heap cho Wi-Fi AP+STA + WebServer + UDP + FreeRTOS)
MAX_SAFE_DRAM_RATIO = 0.60             # < 60% (~196 KB max static RAM, chừa >= 131 KB Heap)
MAX_SAFE_FLASH_RATIO = 0.85            # < 85% (~1.78 MB max trên 2.0 MB app0)


def get_build_dir_from_pio_ini() -> str:
    """Resolve PlatformIO build directory for env:esp32-s3-devkitm-1."""
    build_root = os.path.join(ROOT_DIR, ".pio", "build")
    if os.path.exists(PLATFORMIO_INI):
        with open(PLATFORMIO_INI, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                m = re.match(r"^\s*build_dir\s*=\s*(.+?)\s*$", line)
                if m:
                    build_root = m.group(1)
                    break
    return os.path.join(build_root, "esp32-s3-devkitm-1")


def parse_elf32_dram_usage(elf_path: str) -> dict:
    """
    Pure-Python ELF32 section header parser (không phụ thuộc file .exe bị Windows App Control chặn).
    Trả về kích thước (bytes) của .dram0.data, .dram0.bss và tổng static DRAM.
    """
    with open(elf_path, "rb") as f:
        data = f.read()

    if data[:4] != b"\x7fELF" or data[4] != 1:
        raise ValueError("File không phải ELF32 hợp lệ")

    # ELF32 header (little-endian): e_shoff (offset 32), e_shentsize (46), e_shnum (48), e_shstrndx (50)
    e_shoff = struct.unpack_from("<I", data, 32)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 46)

    # Đọc section header string table
    shstr_off = e_shoff + e_shstrndx * e_shentsize
    shstr_file_off = struct.unpack_from("<I", data, shstr_off + 16)[0]
    shstr_size = struct.unpack_from("<I", data, shstr_off + 20)[0]
    strtab = data[shstr_file_off : shstr_file_off + shstr_size]

    sections = {}
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from("<IIIIII", data, off)
        end_idx = strtab.find(b"\x00", sh_name)
        name = strtab[sh_name:end_idx].decode("ascii", errors="ignore")
        if name:
            sections[name] = {"addr": sh_addr, "size": sh_size, "flags": sh_flags}

    dram_data = sections.get(".dram0.data", {}).get("size", 0)
    dram_bss = sections.get(".dram0.bss", {}).get("size", 0)
    # Cộng thêm .noinit / .ext_ram nếu có trong vùng DRAM (0x3FC80000 - 0x3FD00000)
    extra_dram = 0
    for name, info in sections.items():
        if name not in (".dram0.data", ".dram0.bss") and (info["flags"] & 0x2):  # SHF_ALLOC
            if 0x3FC80000 <= info["addr"] < 0x3FD00000:
                extra_dram += info["size"]

    total_dram = dram_data + dram_bss + extra_dram
    return {
        "dram_data": dram_data,
        "dram_bss": dram_bss,
        "extra_dram": extra_dram,
        "total_dram": total_dram,
    }


class TestEsp32SuperMiniMemoryBudget(unittest.TestCase):
    """Kiểm tra giới hạn RAM & Flash cho ESP32-S3 SuperMini (4MB Flash, 320KB DRAM, no PSRAM)."""

    def test_01_platformio_ini_supermini_flash_config(self):
        """Xác nhận platformio.ini khóa chuẩn 4MB Flash, dio và phân vùng no_ota.csv."""
        self.assertTrue(os.path.exists(PLATFORMIO_INI), "Thiếu file platformio.ini")
        with open(PLATFORMIO_INI, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        self.assertRegex(content, r"board_build\.flash_size\s*=\s*4MB",
                         "ESP32-S3 SuperMini chỉ có 4MB Flash! Không được set 8MB/16MB.")
        self.assertRegex(content, r"board_build\.flash_mode\s*=\s*dio",
                         "ESP32-S3 SuperMini phải dùng flash_mode = dio.")
        self.assertRegex(content, r"board_build\.partitions\s*=\s*no_ota\.csv",
                         "Dự án dùng bảng phân vùng no_ota.csv (2MB app0).")

    def test_02_boot_voice_data_stored_in_flash_progmem(self):
        """Âm thanh khởi động (~109KB) BẮT BUỘC phải đặt trong Flash (PROGMEM / const), cấm nhét vào RAM!"""
        voice_path = os.path.join(SRC_DIR, "boot_voice_data.h")
        self.assertTrue(os.path.exists(voice_path), "Thiếu src/boot_voice_data.h")
        with open(voice_path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(1024)

        self.assertRegex(
            head, r"const\s+int16_t\s+boot_voice_pcm\s*\[[^\]]*\]\s*PROGMEM",
            "NGUY HIỂM TRÀN RAM: boot_voice_pcm (~109KB) phải khai báo `const int16_t boot_voice_pcm[...] PROGMEM`!"
        )

    def test_03_embedded_web_html_stored_in_flash_progmem(self):
        """Giao diện Web HTML5 (~25KB+) phải đặt trong Flash (PROGMEM / const char), không cấp phát động RAM."""
        web_path = os.path.join(SRC_DIR, "embedded_web_server.h")
        self.assertTrue(os.path.exists(web_path), "Thiếu src/embedded_web_server.h")
        with open(web_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        self.assertRegex(
            content, r"const\s+char\s+\w+\s*\[\s*\]\s*PROGMEM",
            "CẢNH BÁO RAM: HTML/CSS trong embedded_web_server.h phải dùng PROGMEM để không ngốn DRAM!"
        )

    def test_04_static_voice_ram_buffer_capped_at_32kb(self):
        """Bộ đệm âm thanh RAM tĩnh s_voice_ram_buffer không được vượt quá 32KB để chừa Heap cho Wi-Fi."""
        audio_path = os.path.join(SRC_DIR, "audio", "audio_subsystem.h")
        with open(audio_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        m = re.search(r"#define\s+VOICE_RAM_BUFFER_MAX\s*\(\s*(\d+)\s*\*\s*1024\s*\)", content)
        self.assertIsNotNone(m, "Không tìm thấy #define VOICE_RAM_BUFFER_MAX trong audio_subsystem.h")
        kb = int(m.group(1))
        self.assertLessEqual(
            kb, 32,
            f"NGUY CƠ CẠN RAM: VOICE_RAM_BUFFER_MAX = {kb}KB vượt giới hạn 32KB của ESP32-S3 SuperMini!"
        )

    def test_05_freertos_task_stacks_within_budget(self):
        """Kiểm tra tổng stack các task FreeRTOS tự tạo không vượt quá 16KB DRAM."""
        total_stack = 0
        task_re = re.compile(r"xTaskCreate(?:PinnedToCore)?\s*\(\s*\w+\s*,\s*\"([^\"]+)\"\s*,\s*(\d+)\s*,")
        for dirpath, _, filenames in os.walk(SRC_DIR):
            for fname in filenames:
                if fname.endswith((".h", ".cpp")):
                    with open(os.path.join(dirpath, fname), "r", encoding="utf-8", errors="ignore") as f:
                        for m in task_re.finditer(f.read()):
                            name, stack = m.group(1), int(m.group(2))
                            self.assertLessEqual(
                                stack, 8192,
                                f"Task '{name}' xin stack {stack} bytes quá lớn (tối đa 8192 bytes/task)!"
                            )
                            total_stack += stack
        self.assertLessEqual(
            total_stack, 16384,
            f"Tổng stack FreeRTOS ({total_stack} bytes) vượt ngưỡng an toàn 16KB!"
        )

    def test_06_compiled_firmware_flash_size_within_supermini_limit(self):
        """Kiểm tra kích thước firmware.bin biên dịch thực tế phải < 85% phân vùng app0 (2.0MB)."""
        build_dir = get_build_dir_from_pio_ini()
        bin_path = os.path.join(build_dir, "firmware.bin")
        if not os.path.exists(bin_path):
            self.skipTest(f"Chưa biên dịch firmware ({bin_path} chưa tồn tại). Chạy 'python -m platformio run' trước.")

        bin_size = os.path.getsize(bin_path)
        ratio = bin_size / ESP32S3_APP0_FLASH_BYTES
        print(f"\n   [MEMORY CHECK] Flash firmware.bin: {bin_size:,} / {ESP32S3_APP0_FLASH_BYTES:,} bytes ({ratio*100:.1f}%)")

        self.assertLess(
            ratio, MAX_SAFE_FLASH_RATIO,
            f"VƯỢT NGƯỠNG FLASH AN TOÀN: {ratio*100:.1f}% >= {MAX_SAFE_FLASH_RATIO*100:.0f}% trên ESP32-S3 SuperMini 4MB!"
        )

    def test_07_compiled_firmware_dram_size_within_supermini_limit(self):
        """Kiểm tra dung lượng Static DRAM thực tế trong firmware.elf phải < 60% của 320KB."""
        build_dir = get_build_dir_from_pio_ini()
        elf_path = os.path.join(build_dir, "firmware.elf")
        if not os.path.exists(elf_path):
            self.skipTest(f"Chưa biên dịch firmware ({elf_path} chưa tồn tại). Chạy 'python -m platformio run' trước.")

        info = parse_elf32_dram_usage(elf_path)
        total_dram = info["total_dram"]
        ratio = total_dram / ESP32S3_DRAM_TOTAL_BYTES
        free_heap_est = ESP32S3_DRAM_TOTAL_BYTES - total_dram
        print(
            f"\n   [MEMORY CHECK] Static DRAM: {total_dram:,} / {ESP32S3_DRAM_TOTAL_BYTES:,} bytes "
            f"({ratio*100:.1f}%) | Ước tính còn lại cho Heap/Wi-Fi: {free_heap_est/1024:.1f} KB"
        )

        self.assertLess(
            ratio, MAX_SAFE_DRAM_RATIO,
            f"VƯỢT NGƯỠNG RAM AN TOÀN: {ratio*100:.1f}% >= {MAX_SAFE_DRAM_RATIO*100:.0f}%! "
            f"ESP32-S3 SuperMini không có PSRAM, cần chừa >= 130KB Heap cho Wi-Fi AP+STA & WebServer."
        )


if __name__ == "__main__":
    unittest.main()
