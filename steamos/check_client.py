#!/usr/bin/env python3
"""Refuse a client folder that is not three 64-bit x86 Windows files, or that names where it was built.

  check_client.py <client folder> [<build folder> ...]
"""
import struct
import sys
from pathlib import Path

FILES = ('CityOfHeroes.exe', 'libc++.dll', 'libunwind.dll')
AMD64, PE32_PLUS = 0x8664, 0x20b


def machine(path):
    data = Path(path).read_bytes()
    if data[:2] != b'MZ':
        raise SystemExit(f'{path}: not a Windows program')
    at = struct.unpack_from('<I', data, 0x3c)[0]
    if data[at:at + 4] != b'PE\0\0':
        raise SystemExit(f'{path}: no PE header')
    return struct.unpack_from('<H', data, at + 4)[0], struct.unpack_from('<H', data, at + 24)[0]


def main(folder, *built_in):
    folder = Path(folder)
    names = sorted(p.name for p in folder.iterdir())
    if names != sorted(FILES):
        raise SystemExit('unexpected files: ' + ', '.join(names))
    for name in FILES:
        if machine(folder / name) != (AMD64, PE32_PLUS):
            raise SystemExit(name + ' is not a 64-bit x86 program')
    data = (folder / FILES[0]).read_bytes()
    for mark in (b'COH_FRAME_TIMES_V1', b'ARMPORT_FRAME_RATE_V1', b'ARMPORT_SCREEN_SIZES', b'ARMPORT_QUICK_LOGIN',
                 b'COH_ENDED_SERVERS', b'COH_SLEEP_V1', b'COH_PAD_V1', b'COH_SERVERS_V1', b'COH_MODE_V1'):
        if mark not in data:
            raise SystemExit('the client lacks ' + mark.decode())
    for place in built_in:
        if str(place).encode() in data:
            raise SystemExit('the client names the folder it was built in: ' + str(place))
    print('three 64-bit x86 files, every switch present')


if __name__ == '__main__':
    main(*sys.argv[1:])
