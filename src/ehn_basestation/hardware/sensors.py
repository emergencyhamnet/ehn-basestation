from __future__ import annotations

import errno
import time


def crc8(data: bytes) -> int:
    crc = 0xFF
    for value in data:
        crc ^= value
        for bit_index in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def signed_value(value: int, bits: int) -> int:
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def adc_voltage(register: bytes) -> float:
    return signed_value(int.from_bytes(register, 'big'), 16) / 16 * 0.002


def read_register(bus, address: int, register: int, length: int) -> bytes:
    from smbus2 import i2c_msg

    response = i2c_msg.read(address, length)
    bus.i2c_rdwr(i2c_msg.write(address, [register]), response)
    return bytes(response)


def write_register(bus, address: int, register: int, data: bytes) -> None:
    from smbus2 import i2c_msg

    bus.i2c_rdwr(i2c_msg.write(address, bytes([register]) + data))


def read_sht40(bus) -> dict:
    from smbus2 import i2c_msg

    bus.i2c_rdwr(i2c_msg.write(0x44, [0xFD]))
    deadline = time.monotonic() + 0.15
    while True:
        response = i2c_msg.read(0x44, 6)
        try:
            bus.i2c_rdwr(response)
            data = bytes(response)
            break
        except OSError as error:
            if error.errno not in (errno.ENXIO, getattr(errno, 'EREMOTEIO', 121), errno.EIO) or time.monotonic() >= deadline:
                raise
    if crc8(data[:2]) != data[2] or crc8(data[3:5]) != data[5]:
        raise ValueError('SHT40 CRC mismatch')
    return {
        'temperature_c': round(-45 + 175 * int.from_bytes(data[:2], 'big') / 65535, 3),
        'humidity_pct': round(max(0, min(100, -6 + 125 * int.from_bytes(data[3:5], 'big') / 65535)), 3),
    }


def read_lps22hh(bus) -> dict:
    if read_register(bus, 0x5C, 0x0F, 1)[0] != 0xB3:
        raise ValueError('Unexpected LPS22HH device identity')
    control1 = read_register(bus, 0x5C, 0x10, 1)[0]
    control2 = read_register(bus, 0x5C, 0x11, 1)[0]
    if control2 & 0x85:
        raise RuntimeError('LPS22HH busy or resetting')
    try:
        write_register(bus, 0x5C, 0x10, bytes([(control1 & 0x8F) | 0x02]))
        write_register(bus, 0x5C, 0x11, bytes([control2 | 0x11]))
        deadline = time.monotonic() + 0.5
        while read_register(bus, 0x5C, 0x11, 1)[0] & 1:
            if time.monotonic() >= deadline:
                raise TimeoutError('LPS22HH conversion timed out')
        while read_register(bus, 0x5C, 0x27, 1)[0] & 3 != 3:
            if time.monotonic() >= deadline:
                raise TimeoutError('LPS22HH data not ready')
        data = read_register(bus, 0x5C, 0x28, 5)
    finally:
        write_register(bus, 0x5C, 0x11, bytes([control2]))
        write_register(bus, 0x5C, 0x10, bytes([control1]))
    if (read_register(bus, 0x5C, 0x10, 1)[0], read_register(bus, 0x5C, 0x11, 1)[0]) != (control1, control2):
        raise RuntimeError('LPS22HH configuration restoration failed')
    return {
        'pressure_hpa': round(int.from_bytes(data[:3], 'little') / 4096, 3),
        'pressure_temperature_c': round(signed_value(int.from_bytes(data[3:], 'little'), 16) / 100, 3),
    }


def read_ads1015(bus) -> dict:
    original = int.from_bytes(read_register(bus, 0x48, 1, 2), 'big')
    readings = {}
    try:
        for channel, name in enumerate(('vin_v', 'vout_v', 'aux_v', 'vbat_v')):
            config = 0x8000 | ((4 + channel) << 12) | 0x0200 | 0x0100 | 0x0080 | 3
            write_register(bus, 0x48, 1, config.to_bytes(2, 'big'))
            deadline = time.monotonic() + 0.15
            while not int.from_bytes(read_register(bus, 0x48, 1, 2), 'big') & 0x8000:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f'ADS1015 channel {channel} timed out')
            raw = read_register(bus, 0x48, 0, 2)
            if int.from_bytes(raw, 'big') & 0xF:
                raise ValueError('ADC output is not ADS1015 12-bit format')
            voltage = adc_voltage(raw)
            if abs(voltage) >= 4.08:
                raise ValueError(f'ADS1015 channel {channel} is saturated')
            readings[name] = voltage
    finally:
        write_register(bus, 0x48, 1, (original & 0x7FFF).to_bytes(2, 'big'))
    restored = int.from_bytes(read_register(bus, 0x48, 1, 2), 'big')
    if restored & 0x7FFF != original & 0x7FFF:
        raise RuntimeError('ADS1015 configuration restoration failed')
    return readings