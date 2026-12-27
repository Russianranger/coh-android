#!/usr/bin/env python3
"""Refuse a folder of freshly built programs that is not what the package installs, or that names where it was built.

  check_client.py <folder> [<build folder> ...]

The folder holds either the client, three 64-bit x86 Windows files, or MissionServer.exe, a 32-bit one.
"""
import struct
import sys
from pathlib import Path

AMD64, I386 = (0x8664, 0x20b), (0x14c, 0x10b)      # machine, and PE32+ or PE32
KNOWN = {
    'CityOfHeroes.exe': (('CityOfHeroes.exe', 'libc++.dll', 'libunwind.dll'), AMD64, (
        b'COH_FRAME_TIMES_V1', b'ARMPORT_FRAME_RATE_V1', b'ARMPORT_SCREEN_SIZES', b'ARMPORT_QUICK_LOGIN',
        b'COH_ENDED_SERVERS', b'COH_SLEEP_V1', b'COH_PAD_V1', b'COH_SERVERS_V1', b'COH_MODE_V1')),
    'MissionServer.exe': (('MissionServer.exe',), I386, (b'COH_MISSION_SERVER_DIR', b'COH_MISSION_SERVER_END')),
}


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
    program = next((name for name in KNOWN if name in names), None)
    if program is None or names != sorted(KNOWN[program][0]):
        raise SystemExit('unexpected files: ' + ', '.join(names))
    files, kind, marks = KNOWN[program]
    for name in files:
        if machine(folder / name) != kind:
            raise SystemExit(f'{name} is not a {64 if kind is AMD64 else 32}-bit x86 program')
    data = (folder / program).read_bytes()
    for mark in marks:
        if mark not in data:
            raise SystemExit(f'{program} lacks {mark.decode()}')
    for place in built_in:
        if str(place).encode() in data:
            raise SystemExit(f'{program} names the folder it was built in: {place}')
    print(f'{program}: {len(files)} file{"s" if len(files) > 1 else ""}, every switch present')


if __name__ == '__main__':
    main(*sys.argv[1:])
