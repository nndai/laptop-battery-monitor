"""
BatteryMonitor — class-based Python implementation following LibreHardwareMonitor logic.

Reads battery information (voltage, power/charge-discharge rate, current,
capacity, temperature, remaining time) by using the same Windows
DeviceIoControl IOCTL calls as LibreHardwareMonitor's Battery.cs / BatteryGroup.cs.

Requirements:
  - Windows OS
  - Python 3.8+

Usage:
    from battery_monitor import BatteryMonitor

    monitor = BatteryMonitor()
    for bat in monitor.batteries:
        print(bat)
        status = monitor.query_status(bat)
        print(status)
    monitor.close()
"""

import ctypes
import ctypes.wintypes as wintypes
import struct
import sys
from ctypes import (
    POINTER, Structure, byref, c_byte, c_char, c_int, c_ulong,
    c_ushort, c_void_p, sizeof, windll,
)

# ──────────────────────────────────────────────────────────────────────
#  Win32 constants
# ──────────────────────────────────────────────────────────────────────

_GENERIC_READ  = 0x80000000
_GENERIC_WRITE = 0x40000000
_FILE_SHARE_READ  = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_OPEN_EXISTING = 3
_FILE_ATTRIBUTE_NORMAL = 0x00000080

_DIGCF_PRESENT          = 0x00000002
_DIGCF_DEVICEINTERFACE  = 0x00000010

_ERROR_NO_MORE_ITEMS       = 259
_ERROR_INSUFFICIENT_BUFFER = 122

# IOCTL codes — exact values from Windows SDK (batclass.h)
_IOCTL_BATTERY_QUERY_TAG         = 0x294040
_IOCTL_BATTERY_QUERY_INFORMATION = 0x294044
_IOCTL_BATTERY_QUERY_STATUS      = 0x29404C

# BATTERY_QUERY_INFORMATION_LEVEL enum
_BatteryInformation     = 0
_BatteryTemperature     = 2
_BatteryEstimatedTime   = 3
_BatteryDeviceName      = 4
_BatteryManufactureName = 5

# Sentinel values
_BATTERY_UNKNOWN_CAPACITY = 0xFFFFFFFF
_BATTERY_UNKNOWN_VOLTAGE  = 0xFFFFFFFF
_BATTERY_UNKNOWN_RATE     = 0x80000000
_BATTERY_UNKNOWN_TIME     = 0xFFFFFFFF

_BATTERY_SYSTEM_BATTERY = 0x80000000

_CHEMISTRY_MAP = {
    b"PbAc": "Lead Acid",
    b"LION": "Lithium Ion",
    b"Li-I": "Lithium Ion",
    b"NiCd": "Nickel-Cadmium",
    b"NiMH": "Nickel-Metal Hydride",
    b"NiZn": "Nickel-Zinc",
}


# ──────────────────────────────────────────────────────────────────────
#  Win32 Structures
# ──────────────────────────────────────────────────────────────────────

class _GUID(Structure):
    _fields_ = [
        ("Data1", c_ulong), ("Data2", c_ushort), ("Data3", c_ushort),
        ("Data4", c_byte * 8),
    ]

class _SP_DEVICE_INTERFACE_DATA(Structure):
    _fields_ = [
        ("cbSize", c_ulong), ("InterfaceClassGuid", _GUID),
        ("Flags", c_ulong), ("Reserved", POINTER(c_ulong)),
    ]

class _BATTERY_QUERY_INFORMATION(Structure):
    _fields_ = [
        ("BatteryTag", c_ulong), ("InformationLevel", c_ulong), ("AtRate", c_int),
    ]

class _BATTERY_INFORMATION(Structure):
    _fields_ = [
        ("Capabilities", c_ulong), ("Technology", c_byte), ("Reserved", c_byte * 3),
        ("Chemistry", c_char * 4), ("DesignedCapacity", c_ulong),
        ("FullChargedCapacity", c_ulong), ("DefaultAlert1", c_ulong),
        ("DefaultAlert2", c_ulong), ("CriticalBias", c_ulong), ("CycleCount", c_ulong),
    ]

class _BATTERY_WAIT_STATUS(Structure):
    _fields_ = [
        ("BatteryTag", c_ulong), ("Timeout", c_ulong), ("PowerState", c_ulong),
        ("LowCapacity", c_ulong), ("HighCapacity", c_ulong),
    ]

class _BATTERY_STATUS(Structure):
    _fields_ = [
        ("PowerState", c_ulong), ("Capacity", c_ulong),
        ("Voltage", c_ulong), ("Rate", c_int),
    ]


# ──────────────────────────────────────────────────────────────────────
#  Win32 API bindings
# ──────────────────────────────────────────────────────────────────────

_setupapi = windll.SetupAPI
_kernel32 = windll.kernel32

_setupapi.SetupDiGetClassDevsW.argtypes = [POINTER(_GUID), ctypes.c_wchar_p, wintypes.HWND, c_ulong]
_setupapi.SetupDiGetClassDevsW.restype  = c_void_p
_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [c_void_p, c_void_p, POINTER(_GUID), c_ulong, POINTER(_SP_DEVICE_INTERFACE_DATA)]
_setupapi.SetupDiEnumDeviceInterfaces.restype  = ctypes.c_bool
_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [c_void_p, POINTER(_SP_DEVICE_INTERFACE_DATA), c_void_p, c_ulong, POINTER(c_ulong), c_void_p]
_setupapi.SetupDiGetDeviceInterfaceDetailW.restype = ctypes.c_bool
_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [c_void_p]
_setupapi.SetupDiDestroyDeviceInfoList.restype  = ctypes.c_bool

_kernel32.CreateFileW.argtypes = [ctypes.c_wchar_p, c_ulong, c_ulong, c_void_p, c_ulong, c_ulong, c_void_p]
_kernel32.CreateFileW.restype  = wintypes.HANDLE
_kernel32.DeviceIoControl.argtypes = [wintypes.HANDLE, c_ulong, c_void_p, c_ulong, c_void_p, c_ulong, POINTER(c_ulong), c_void_p]
_kernel32.DeviceIoControl.restype = ctypes.c_bool
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype  = ctypes.c_bool


def _is_invalid_handle(h):
    try:
        return h == wintypes.HANDLE(-1).value or h == -1
    except (OverflowError, TypeError):
        return False


# ──────────────────────────────────────────────────────────────────────
#  BatteryMonitor class
# ──────────────────────────────────────────────────────────────────────

class BatteryMonitor:
    """
    Enumerates and monitors system batteries using Windows DeviceIoControl,
    following the same logic as LibreHardwareMonitor's Battery.cs / BatteryGroup.cs.
    """

    def __init__(self):
        self._batteries = []
        self._enumerate()

    @property
    def batteries(self):
        """List of detected battery info dicts."""
        return list(self._batteries)

    @property
    def has_battery(self):
        """True if at least one system battery was found."""
        return len(self._batteries) > 0

    def _enumerate(self):
        """Enumerate battery devices via SetupDi* API (BatteryGroup.cs constructor)."""
        guid = _GUID()
        guid.Data1 = 0x72631E54
        guid.Data2 = 0x78A4
        guid.Data3 = 0x11D0
        guid.Data4 = (c_byte * 8)(0xBC, 0xF7, 0x00, 0xAA, 0x00, 0xB7, 0xB3, 0x2A)

        hdev = _setupapi.SetupDiGetClassDevsW(
            byref(guid), None, None,
            _DIGCF_PRESENT | _DIGCF_DEVICEINTERFACE,
        )
        if hdev is None:
            return

        idx = 0
        while True:
            iface_data = _SP_DEVICE_INTERFACE_DATA()
            iface_data.cbSize = sizeof(_SP_DEVICE_INTERFACE_DATA)

            if not _setupapi.SetupDiEnumDeviceInterfaces(hdev, None, byref(guid), idx, byref(iface_data)):
                if ctypes.GetLastError() == _ERROR_NO_MORE_ITEMS:
                    break
                idx += 1
                continue

            cb_required = c_ulong(0)
            _setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, byref(iface_data), None, 0, byref(cb_required), None)
            if ctypes.GetLastError() != _ERROR_INSUFFICIENT_BUFFER:
                idx += 1
                continue

            buf_size = cb_required.value
            buf = ctypes.create_string_buffer(buf_size)
            cb_size_val = 8 if struct.calcsize("P") == 8 else 6
            struct.pack_into("I", buf, 0, cb_size_val)

            if not _setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, byref(iface_data), buf, buf_size, byref(cb_required), None
            ):
                idx += 1
                continue

            device_path = buf.raw[4:].decode("utf-16-le").split("\x00")[0]

            handle = _kernel32.CreateFileW(
                device_path, _GENERIC_READ | _GENERIC_WRITE,
                _FILE_SHARE_READ | _FILE_SHARE_WRITE,
                None, _OPEN_EXISTING, _FILE_ATTRIBUTE_NORMAL, None,
            )
            if _is_invalid_handle(handle):
                idx += 1
                continue

            dw_wait = c_ulong(0)
            battery_tag = c_ulong(0)
            bytes_returned = c_ulong(0)
            if not _kernel32.DeviceIoControl(
                handle, _IOCTL_BATTERY_QUERY_TAG,
                byref(dw_wait), sizeof(dw_wait),
                byref(battery_tag), sizeof(battery_tag),
                byref(bytes_returned), None,
            ):
                _kernel32.CloseHandle(handle)
                idx += 1
                continue

            bqi = _BATTERY_QUERY_INFORMATION()
            bqi.BatteryTag = battery_tag.value
            bqi.InformationLevel = _BatteryInformation
            bi = _BATTERY_INFORMATION()

            if not _kernel32.DeviceIoControl(
                handle, _IOCTL_BATTERY_QUERY_INFORMATION,
                byref(bqi), sizeof(bqi),
                byref(bi), sizeof(bi),
                byref(bytes_returned), None,
            ):
                _kernel32.CloseHandle(handle)
                idx += 1
                continue

            if not (bi.Capabilities & _BATTERY_SYSTEM_BATTERY):
                _kernel32.CloseHandle(handle)
                idx += 1
                continue

            # Query name
            bqi.InformationLevel = _BatteryDeviceName
            name_buf = ctypes.create_unicode_buffer(100)
            if _kernel32.DeviceIoControl(
                handle, _IOCTL_BATTERY_QUERY_INFORMATION,
                byref(bqi), sizeof(bqi), name_buf, 200,
                byref(bytes_returned), None,
            ):
                battery_name = name_buf.value
            else:
                battery_name = "Unknown Battery"

            # Query manufacturer
            bqi.InformationLevel = _BatteryManufactureName
            mfr_buf = ctypes.create_unicode_buffer(100)
            if _kernel32.DeviceIoControl(
                handle, _IOCTL_BATTERY_QUERY_INFORMATION,
                byref(bqi), sizeof(bqi), mfr_buf, 200,
                byref(bytes_returned), None,
            ):
                manufacturer = mfr_buf.value
            else:
                manufacturer = "Unknown"

            # Static info
            chem_raw = bytes(bi.Chemistry).rstrip(b"\x00")
            chemistry = "Unknown"
            for key, val in _CHEMISTRY_MAP.items():
                if key.rstrip(b"\x00") == chem_raw:
                    chemistry = val
                    break

            designed_cap = bi.DesignedCapacity if bi.DesignedCapacity != _BATTERY_UNKNOWN_CAPACITY else None
            full_cap = bi.FullChargedCapacity if bi.FullChargedCapacity != _BATTERY_UNKNOWN_CAPACITY else None
            degradation = None
            if designed_cap and full_cap:
                degradation = 100.0 - (full_cap * 100.0 / designed_cap)
            cycle_count = bi.CycleCount if bi.CycleCount != 0 else None

            self._batteries.append({
                "handle": handle,
                "tag": battery_tag.value,
                "name": battery_name,
                "manufacturer": manufacturer,
                "chemistry": chemistry,
                "designed_capacity_mWh": designed_cap,
                "full_charged_capacity_mWh": full_cap,
                "degradation_pct": degradation,
                "cycle_count": cycle_count,
            })
            idx += 1

        _setupapi.SetupDiDestroyDeviceInfoList(hdev)

    def query_status(self, battery_index=0):
        """
        Query real-time battery status — mirrors Battery.cs Update().

        Args:
            battery_index: Index of battery in self.batteries list (default 0).

        Returns:
            dict with keys: voltage_V, charge_discharge_rate_W,
            charge_discharge_current_A, rate_direction, remaining_capacity_mWh,
            charge_level_pct, temperature_C, remaining_time_s, remaining_time_fmt.
        """
        if battery_index >= len(self._batteries):
            return {}

        bat = self._batteries[battery_index]
        handle = bat["handle"]
        tag = bat["tag"]
        result = {}
        bytes_returned = c_ulong(0)

        # BATTERY_STATUS query (Battery.cs line 138-198)
        bws = _BATTERY_WAIT_STATUS()
        bws.BatteryTag = tag
        bs = _BATTERY_STATUS()

        if _kernel32.DeviceIoControl(
            handle, _IOCTL_BATTERY_QUERY_STATUS,
            byref(bws), sizeof(bws),
            byref(bs), sizeof(bs),
            byref(bytes_returned), None,
        ):
            # Remaining capacity (mWh)
            if bs.Capacity != _BATTERY_UNKNOWN_CAPACITY:
                result["remaining_capacity_mWh"] = bs.Capacity
            else:
                result["remaining_capacity_mWh"] = None

            # Voltage (mV → V)
            if bs.Voltage != _BATTERY_UNKNOWN_VOLTAGE:
                result["voltage_V"] = bs.Voltage / 1000.0
            else:
                result["voltage_V"] = None

            # Rate (mW → W, signed)
            rate_raw = bs.Rate
            if ctypes.c_uint(rate_raw).value == _BATTERY_UNKNOWN_RATE:
                result["charge_discharge_rate_W"] = None
                result["charge_discharge_current_A"] = None
                result["rate_direction"] = None
            else:
                rate_watts = rate_raw / 1000.0
                result["charge_discharge_rate_W"] = abs(rate_watts)

                if result["voltage_V"] and result["voltage_V"] != 0:
                    result["charge_discharge_current_A"] = abs(rate_watts / result["voltage_V"])
                else:
                    result["charge_discharge_current_A"] = None

                if rate_watts > 0:
                    result["rate_direction"] = "Charging"
                elif rate_watts < 0:
                    result["rate_direction"] = "Discharging"
                else:
                    result["rate_direction"] = "Idle"

            # Charge level
            full_cap = bat.get("full_charged_capacity_mWh")
            if result.get("remaining_capacity_mWh") is not None and full_cap:
                result["charge_level_pct"] = result["remaining_capacity_mWh"] * 100.0 / full_cap
            else:
                result["charge_level_pct"] = None
        else:
            result.update({
                "remaining_capacity_mWh": None, "voltage_V": None,
                "charge_discharge_rate_W": None, "charge_discharge_current_A": None,
                "rate_direction": None, "charge_level_pct": None,
            })

        # Estimated run time (Battery.cs line 201-222)
        bqi = _BATTERY_QUERY_INFORMATION()
        bqi.BatteryTag = tag
        bqi.InformationLevel = _BatteryEstimatedTime
        estimated_time = c_ulong(0)
        if _kernel32.DeviceIoControl(
            handle, _IOCTL_BATTERY_QUERY_INFORMATION,
            byref(bqi), sizeof(bqi),
            byref(estimated_time), sizeof(estimated_time),
            byref(bytes_returned), None,
        ):
            if estimated_time.value != _BATTERY_UNKNOWN_TIME:
                secs = estimated_time.value
                h, m, s = secs // 3600, (secs % 3600) // 60, secs % 60
                result["remaining_time_s"] = secs
                result["remaining_time_fmt"] = f"{h}h {m}m {s}s"
            else:
                result["remaining_time_s"] = None
                result["remaining_time_fmt"] = None
        else:
            result["remaining_time_s"] = None
            result["remaining_time_fmt"] = None

        # Temperature (Battery.cs line 224-240)
        bqi.InformationLevel = _BatteryTemperature
        temperature = c_ulong(0)
        if _kernel32.DeviceIoControl(
            handle, _IOCTL_BATTERY_QUERY_INFORMATION,
            byref(bqi), sizeof(bqi),
            byref(temperature), sizeof(temperature),
            byref(bytes_returned), None,
        ):
            result["temperature_C"] = (temperature.value / 10.0) - 273.15
        else:
            result["temperature_C"] = None

        return result

    def close(self):
        """Close all battery handles."""
        for bat in self._batteries:
            try:
                _kernel32.CloseHandle(bat["handle"])
            except Exception:
                pass
        self._batteries.clear()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def __del__(self):
        self.close()


# ──────────────────────────────────────────────────────────────────────
#  Standalone usage
# ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if sys.platform != "win32":
        print("This script only works on Windows.")
        sys.exit(1)

    with BatteryMonitor() as monitor:
        if not monitor.has_battery:
            print("No system batteries found.")
            sys.exit(0)

        for i, bat in enumerate(monitor.batteries, start=1):
            status = monitor.query_status(i - 1)

            print("=" * 60)
            print(f"  Battery #{i}: {bat['name']}")
            print("=" * 60)
            print(f"  Manufacturer       : {bat['manufacturer']}")
            print(f"  Chemistry          : {bat['chemistry']}")
            if bat["designed_capacity_mWh"] is not None:
                print(f"  Designed Capacity  : {bat['designed_capacity_mWh']} mWh")
            if bat["full_charged_capacity_mWh"] is not None:
                print(f"  Full-Charged Cap.  : {bat['full_charged_capacity_mWh']} mWh")
            if bat["degradation_pct"] is not None:
                print(f"  Degradation Level  : {bat['degradation_pct']:.2f} %")
            if bat["cycle_count"] is not None:
                print(f"  Cycle Count        : {bat['cycle_count']}")

            print("-" * 60)
            if status.get("voltage_V") is not None:
                print(f"  Voltage            : {status['voltage_V']:.3f} V")
            if status.get("charge_discharge_rate_W") is not None:
                d = status.get("rate_direction", "")
                print(f"  {d} Rate        : {status['charge_discharge_rate_W']:.1f} W")
            if status.get("charge_discharge_current_A") is not None:
                d = status.get("rate_direction", "")
                print(f"  {d} Current     : {status['charge_discharge_current_A']:.3f} A")
            if status.get("charge_level_pct") is not None:
                print(f"  Charge Level       : {status['charge_level_pct']:.2f} %")
            if status.get("temperature_C") is not None:
                print(f"  Temperature        : {status['temperature_C']:.1f} °C")
            if status.get("remaining_time_fmt") is not None:
                print(f"  Remaining Time     : {status['remaining_time_fmt']}")
            print()
