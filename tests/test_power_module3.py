import math
import os
import re
import unittest

POWER_HEADER_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "src",
    "power_manager.h",
)


def calculate_soc(v: float) -> int:
    """
    Python reference model for PowerManager::calculateSoC(float v)
    8-segment piecewise linear approximation for 1S Li-ion cell.
    """
    if v >= 4.18:
        return 100
    if v >= 4.05:
        return int(90.0 + (v - 4.05) / (4.18 - 4.05) * 10.0)
    if v >= 3.95:
        return int(80.0 + (v - 3.95) / (4.05 - 3.95) * 10.0)
    if v >= 3.85:
        return int(65.0 + (v - 3.85) / (3.95 - 3.85) * 15.0)
    if v >= 3.75:
        return int(50.0 + (v - 3.75) / (3.85 - 3.75) * 15.0)
    if v >= 3.68:
        return int(35.0 + (v - 3.68) / (3.75 - 3.68) * 15.0)
    if v >= 3.55:
        return int(15.0 + (v - 3.55) / (3.68 - 3.55) * 20.0)
    if v >= 3.30:
        return int(5.0 + (v - 3.30) / (3.55 - 3.30) * 10.0)
    if v > 3.10:
        return int((v - 3.10) / (3.30 - 3.10) * 5.0)
    return 0


def determine_power_source(current_ma: float) -> str:
    """
    Classifies power source from net current:
    > +30mA: Charging (Mains USB-C)
    < -30mA: Discharging (Battery UPS)
    else: Idle / Mains Full
    """
    if current_ma > 30.0:
        return "MAINS_CHARGING"
    elif current_ma < -30.0:
        return "BATTERY_UPS"
    else:
        return "MAINS_IDLE"


def check_protection_levels(voltage_v: float, percent: int, on_battery: bool):
    """
    Evaluates UVLO levels:
    - Critical (< 3.10V or <= 2%): Standby cutoff
    - Low Battery (< 3.35V or <= 10%): Cap brightness <= 20%
    """
    if not on_battery:
        return {"low_battery": False, "critical": False, "capped_brightness": None}
    
    is_critical = (voltage_v <= 3.10 or percent <= 2)
    is_low = (voltage_v <= 3.35 or percent <= 10)
    
    capped_br = 0 if is_critical else (20 if is_low else None)
    return {
        "low_battery": is_low,
        "critical": is_critical,
        "capped_brightness": capped_br
    }


class TestPowerManagerModule3(unittest.TestCase):

    def test_battery_soc_estimation(self):
        """Kiểm tra ước lượng SoC ở các dải điện áp Li-ion 1S"""
        # Đầy pin
        self.assertEqual(calculate_soc(4.20), 100)
        self.assertEqual(calculate_soc(4.18), 100)
        
        # Vùng điện áp danh định (3.7V - 4.0V)
        self.assertTrue(80 <= calculate_soc(4.00) <= 90)
        self.assertTrue(50 <= calculate_soc(3.80) <= 65)
        self.assertTrue(35 <= calculate_soc(3.70) <= 50)
        
        # Vùng xả sâu
        self.assertTrue(15 <= calculate_soc(3.60) <= 35)
        self.assertTrue(5 <= calculate_soc(3.40) <= 15)
        
        # Vùng cạn kiệt
        self.assertTrue(calculate_soc(3.20) < 5)
        self.assertEqual(calculate_soc(3.05), 0)

    def test_power_path_detection(self):
        """Kiểm tra nhận diện chiều dòng sạc / xả UPS"""
        # Cắm sạc USB-C dòng dương
        self.assertEqual(determine_power_source(500.0), "MAINS_CHARGING")
        self.assertEqual(determine_power_source(120.0), "MAINS_CHARGING")
        
        # Xả pin dòng âm (chạy UPS khi mất điện)
        self.assertEqual(determine_power_source(-250.0), "BATTERY_UPS")
        self.assertEqual(determine_power_source(-800.0), "BATTERY_UPS")
        
        # Dòng cân bằng / Idle
        self.assertEqual(determine_power_source(5.0), "MAINS_IDLE")
        self.assertEqual(determine_power_source(-10.0), "MAINS_IDLE")

    def test_uvlo_hardware_protection(self):
        """Kiểm tra các cấp độ bảo vệ Under-Voltage Lockout (UVLO)"""
        # Khi cắm sạc điện thoại USB-C, không bao giờ kích hoạt UVLO
        res_mains = check_protection_levels(3.25, 3, on_battery=False)
        self.assertFalse(res_mains["low_battery"])
        self.assertFalse(res_mains["critical"])
        
        # Khi chạy bằng pin và pin bình thường (3.8V, 60%)
        res_normal = check_protection_levels(3.80, 60, on_battery=True)
        self.assertFalse(res_normal["low_battery"])
        self.assertFalse(res_normal["critical"])
        self.assertIsNone(res_normal["capped_brightness"])
        
        # Khi pin yếu (3.30V, 8%) -> Cần hạ sáng <= 20%
        res_low = check_protection_levels(3.30, 8, on_battery=True)
        self.assertTrue(res_low["low_battery"])
        self.assertFalse(res_low["critical"])
        self.assertEqual(res_low["capped_brightness"], 20)
        
        # Khi pin cạn kiệt khẩn cấp (3.05V, 0%) -> Cắt tải về 0% Standby
        res_crit = check_protection_levels(3.05, 0, on_battery=True)
        self.assertTrue(res_crit["critical"])
        self.assertEqual(res_crit["capped_brightness"], 0)


class PowerBatteryStabilitySim:
    """Behavioral mirror of the hardened PowerManager Fuel Gauge in src/power_manager.h."""

    BATTERY_NOMINAL_MAH = 5300.0
    V_THRESH_ESP32_CHARGE = 4.90
    V_THRESH_MODULE_CHARGE = 4.48
    V_VALID_MIN = 2.50
    V_VALID_MAX = 6.50
    VIRTUAL_CHARGE_RATE_MA = 800.0
    BOOST_CURRENT_RATIO = 1.54
    SOC_LOW_BATTERY = 10
    SOC_CRITICAL_CUTOFF = 2
    BOOT_GRACE_MS = 5000
    SOURCE_TRANSITION_GRACE_MS = 5000
    ANCHOR_20_SAMPLES = 30
    ANCHOR_5_SAMPLES = 30
    ANCHOR_0_SAMPLES = 12

    def __init__(self, initial_percent: int = 100, start_ms: int = 0):
        self.rem_mah = self.BATTERY_NOMINAL_MAH * (initial_percent / 100.0)
        self.battery_percent = initial_percent
        self.source = "BATTERY"
        self.is_charging = False
        self.is_low_battery = False
        self.is_critical = False
        self.v_filtered = 0.0
        self.i_filtered = 0.0
        self.low_v_charge_count = 0
        self.boot_ms = start_ms
        self.source_changed_ms = start_ms
        self.charging_start_ms = 0
        self.anchor_20_count = 0
        self.anchor_5_count = 0
        self.anchor_0_count = 0

    def _reset_anchor_counters(self):
        self.anchor_20_count = 0
        self.anchor_5_count = 0
        self.anchor_0_count = 0

    def step(self, now_ms: int, v_raw: float, i_raw: float, delta_sec: float = 0.5, hw_cdc_plugged: bool = False) -> bool:
        if (not math.isfinite(v_raw)) or v_raw < self.V_VALID_MIN or v_raw > self.V_VALID_MAX or (not math.isfinite(i_raw)):
            return False

        if self.v_filtered < self.V_VALID_MIN:
            self.v_filtered = v_raw
            self.i_filtered = i_raw
        else:
            self.v_filtered = 0.70 * v_raw + 0.30 * self.v_filtered
            self.i_filtered = 0.70 * i_raw + 0.30 * self.i_filtered

        prev_source = self.source
        current_mag = abs(self.i_filtered)
        low_v_charge_candidate = (
            self.v_filtered <= self.V_THRESH_MODULE_CHARGE
            and self.v_filtered >= 4.00
            and current_mag < 260.0
        )
        if low_v_charge_candidate:
            if self.low_v_charge_count < 3:
                self.low_v_charge_count += 1
        else:
            if self.low_v_charge_count > 0:
                self.low_v_charge_count -= 1

        is_charging_module = self.low_v_charge_count >= 2
        charge_zone = low_v_charge_candidate or (self.low_v_charge_count > 0)
        is_direct_usb = ((self.v_filtered >= self.V_THRESH_ESP32_CHARGE) or hw_cdc_plugged) and (not is_charging_module)

        if is_charging_module:
            if prev_source == "BATTERY":
                self.source_changed_ms = now_ms
            self._reset_anchor_counters()
            if self.charging_start_ms == 0:
                self.charging_start_ms = now_ms
            if delta_sec > 0.0:
                self.rem_mah += (self.VIRTUAL_CHARGE_RATE_MA * delta_sec) / 3600.0
            if self.rem_mah >= self.BATTERY_NOMINAL_MAH:
                self.rem_mah = self.BATTERY_NOMINAL_MAH
                self.source = "MAINS_IDLE"
            else:
                self.source = "MAINS"
            self.is_charging = True
            self.is_low_battery = False
            self.is_critical = False
        elif is_direct_usb:
            if prev_source == "BATTERY":
                self.source_changed_ms = now_ms
            self._reset_anchor_counters()
            self.charging_start_ms = 0
            self.source = "DIRECT_DC"
            self.is_charging = False
            self.is_low_battery = False
            self.is_critical = False
        else:
            if prev_source != "BATTERY":
                self.source_changed_ms = now_ms
                self._reset_anchor_counters()
            self.charging_start_ms = 0
            self.source = "BATTERY"
            self.is_charging = False
            if delta_sec > 0.0:
                load_current = current_mag if current_mag > 5.0 else 6.0
                self.rem_mah -= (load_current * self.BOOST_CURRENT_RATIO * delta_sec) / 3600.0
                if self.rem_mah < 0.0:
                    self.rem_mah = 0.0

            in_grace = (
                (now_ms - self.boot_ms < self.BOOT_GRACE_MS)
                or (now_ms - self.source_changed_ms < self.SOURCE_TRANSITION_GRACE_MS)
            )
            if (not in_grace) and (not charge_zone) and delta_sec > 0.0:
                heavy_or_below_charge = (current_mag >= 260.0) or (self.v_filtered < 4.00)

                if self.v_filtered <= 4.10 and heavy_or_below_charge:
                    self.anchor_0_count = min(self.ANCHOR_0_SAMPLES, self.anchor_0_count + 1)
                    if self.anchor_0_count >= self.ANCHOR_0_SAMPLES:
                        self.rem_mah = 0.0
                else:
                    self.anchor_0_count = 0

                if self.v_filtered <= 4.30 and heavy_or_below_charge:
                    self.anchor_5_count = min(self.ANCHOR_5_SAMPLES, self.anchor_5_count + 1)
                    if self.anchor_5_count >= self.ANCHOR_5_SAMPLES and self.rem_mah > 0.05 * self.BATTERY_NOMINAL_MAH:
                        self.rem_mah = 0.05 * self.BATTERY_NOMINAL_MAH
                else:
                    self.anchor_5_count = 0

                if self.v_filtered <= 4.45 and current_mag >= 260.0:
                    self.anchor_20_count = min(self.ANCHOR_20_SAMPLES, self.anchor_20_count + 1)
                    if self.anchor_20_count >= self.ANCHOR_20_SAMPLES and self.rem_mah > 0.20 * self.BATTERY_NOMINAL_MAH:
                        self.rem_mah = 0.20 * self.BATTERY_NOMINAL_MAH
                else:
                    self.anchor_20_count = 0
            else:
                self._reset_anchor_counters()

        self.battery_percent = max(0, min(100, int(round((self.rem_mah / self.BATTERY_NOMINAL_MAH) * 100.0))))
        if self.source == "BATTERY":
            self.is_low_battery = self.battery_percent <= self.SOC_LOW_BATTERY
            self.is_critical = self.battery_percent <= self.SOC_CRITICAL_CUTOFF
        else:
            self.is_low_battery = False
            self.is_critical = False
        return True


class TestBatteryStabilityModule3(unittest.TestCase):
    """Kiểm thử hồi quy ổn định hóa % Pin (Fuel Gauge) trong src/power_manager.h."""

    def test_plug_charger_dip_never_drops_100_to_5(self):
        sim = PowerBatteryStabilitySim(initial_percent=100, start_ms=0)
        t = 0
        # Chạy pin ổn định qua boot grace period
        for _ in range(14):
            t += 500
            sim.step(t, 4.58, 155.0)
        self.assertEqual(sim.battery_percent, 100)

        # Cắm mạch sạc: mẫu 1 sụt thoáng 4.25V, mẫu 2 vào vùng sạc 4.35V
        t += 500
        sim.step(t, 4.25, 155.0)
        self.assertEqual(sim.battery_percent, 100, "Không được chém 100% -> 5% ở mẫu cắm sạc đầu tiên!")
        t += 500
        sim.step(t, 4.35, 155.0)
        self.assertTrue(sim.is_charging)
        self.assertEqual(sim.battery_percent, 100)

    def test_unplug_charger_early_never_jumps_to_100(self):
        sim = PowerBatteryStabilitySim(initial_percent=50, start_ms=0)
        t = 0
        for _ in range(12):
            t += 500
            sim.step(t, 4.58, 155.0)
        # Cắm sạc 5 giây (10 mẫu)
        for _ in range(10):
            t += 500
            sim.step(t, 4.36, 155.0)
        self.assertTrue(sim.is_charging)
        pct_before_unplug = sim.battery_percent
        self.assertTrue(49 <= pct_before_unplug <= 52)

        # Rút sạc sớm về chạy pin (4.60V, 150mA)
        for _ in range(10):
            t += 500
            sim.step(t, 4.60, 150.0)
        self.assertEqual(sim.source, "BATTERY")
        self.assertTrue(49 <= sim.battery_percent <= 52, "Rút sạc sớm không được nhảy vọt lên 100%!")

    def test_i2c_zero_volt_glitch_ignored(self):
        sim = PowerBatteryStabilitySim(initial_percent=75, start_ms=0)
        t = 0
        for _ in range(12):
            t += 500
            sim.step(t, 4.58, 155.0)
        pct_before = sim.battery_percent

        # Lỗi đọc I2C liên tiếp trả về 0.0V hoặc 9.9V
        for bad_v in (0.0, 0.0, 9.9, 1.2, -0.5, float("nan")):
            t += 500
            accepted = sim.step(t, bad_v, 155.0)
            self.assertFalse(accepted)
        self.assertEqual(sim.battery_percent, pct_before)
        self.assertGreater(sim.v_filtered, 4.50)

    def test_boot_grace_and_brief_load_droop_never_chop_soc(self):
        sim = PowerBatteryStabilitySim(initial_percent=80, start_ms=0)
        # Boot sụt áp 4.20V dưới tải 400mA trong 4 giây đầu (in boot grace)
        t = 0
        for _ in range(8):
            t += 500
            sim.step(t, 4.20, 400.0)
        self.assertGreaterEqual(sim.battery_percent, 79)

        # Ổn định qua boot grace
        for _ in range(12):
            t += 500
            sim.step(t, 4.58, 155.0)
        # Bật LED sáng mạnh thoáng qua 5 giây (10 mẫu < 30 mẫu debounce)
        for _ in range(10):
            t += 500
            sim.step(t, 4.35, 500.0)
        self.assertGreaterEqual(sim.battery_percent, 78, "Sụt áp thoáng qua 5s không được chém pin về 20%/5%!")

    def test_genuine_sustained_depleted_battery_triggers_anchor_and_uvlo(self):
        sim = PowerBatteryStabilitySim(initial_percent=80, start_ms=0)
        t = 0
        for _ in range(12):
            t += 500
            sim.step(t, 4.58, 155.0)

        # Tải nặng 400mA ghì áp <= 4.25V liên tục >= 15s (32 mẫu để EMA ổn định và đủ 30 mẫu debounce)
        for _ in range(36):
            t += 500
            sim.step(t, 4.25, 400.0)
        self.assertLessEqual(sim.battery_percent, 5)
        self.assertTrue(sim.is_low_battery)

        # Sập sâu 3.95V liên tục >= 6s (16 mẫu để đủ EMA + 12 mẫu debounce)
        for _ in range(16):
            t += 500
            sim.step(t, 3.95, 200.0)
        self.assertEqual(sim.battery_percent, 0)
        self.assertTrue(sim.is_critical)

    def test_monotonicity_across_modes(self):
        sim = PowerBatteryStabilitySim(initial_percent=60, start_ms=0)
        t = 0
        # 1. Xả pin: không bao giờ tăng
        prev = sim.battery_percent
        for _ in range(20):
            t += 500
            sim.step(t, 4.58, 300.0)
            self.assertLessEqual(sim.battery_percent, prev)
            prev = sim.battery_percent

        # 2. Direct DC: đóng băng %
        for _ in range(10):
            t += 500
            sim.step(t, 4.98, 0.2, hw_cdc_plugged=True)
        self.assertEqual(sim.source, "DIRECT_DC")
        dc_pct = sim.battery_percent
        for _ in range(20):
            t += 500
            sim.step(t, 4.98, 0.2, hw_cdc_plugged=True)
            self.assertEqual(sim.battery_percent, dc_pct)

        # 3. Sạc mạch nhỏ: không bao giờ giảm
        prev = sim.battery_percent
        for _ in range(30):
            t += 500
            sim.step(t, 4.36, 155.0)
            self.assertGreaterEqual(sim.battery_percent, prev)
            prev = sim.battery_percent

    def test_source_code_regression_guards(self):
        with open(POWER_HEADER_PATH, "r", encoding="utf-8") as f:
            code = f.read()

        clean = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
        clean = re.sub(r"//[^\n]*", "", clean)

        for required in (
            "V_VALID_MIN",
            "V_VALID_MAX",
            "BOOT_GRACE_MS",
            "SOURCE_TRANSITION_GRACE_MS",
            "ANCHOR_20_SAMPLES",
            "ANCHOR_5_SAMPLES",
            "ANCHOR_0_SAMPLES",
            "V_THRESH_MODULE_CHARGE = 4.48f",
            "bus_voltage_v <= 4.25f",
        ):
            self.assertIn(required, clean, f"Thiếu guard ổn định pin '{required}' trong src/power_manager.h!")

        self.assertNotIn(
            "m_rem_mah <= 0.02f * BATTERY_NOMINAL_MAH",
            clean,
            "Không được khôi phục logic lò xo tự nhảy 100% khi <= 2%!",
        )


if __name__ == '__main__':
    unittest.main()
