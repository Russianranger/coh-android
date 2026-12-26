#!/usr/bin/env python3
"""Play a controller for a test: pad.py FILE STEP ...

FILE is what tests/fake_xinput.c reads. Steps, in order:
  A  B  X  Y  LB  RB  L3  R3  view  menu  up  down  left  right     press and let go
  LT+A  RT+X  LT+RT+up  LB+A ...                                    hold the first ones meanwhile
  hold:LT+A  free                                                   keep them until "free", also beside what follows
  lstick:X,Y  rstick:X,Y                                            from -1 to 1, right and down positive; stays
  wait:SECONDS   off                                                off: the controller is gone
  time:SECONDS                                                      how long a press lasts from here on (0.25)
"""
import os
import sys
import time

BITS = {'up': 1, 'down': 2, 'left': 4, 'right': 8, 'menu': 0x10, 'view': 0x20, 'L3': 0x40, 'R3': 0x80,
        'LB': 0x100, 'RB': 0x200, 'A': 0x1000, 'B': 0x2000, 'X': 0x4000, 'Y': 0x8000}


class Pad:
    def __init__(self, path):
        self.path, self.sticks, self.press, self.kept = path, [0, 0, 0, 0], 0.25, set()
        self.write(())

    def write(self, names):
        names = self.kept | set(names)
        bits = sum(BITS[name] for name in names if name in BITS)
        lt, rt = (255 if name in names else 0 for name in ('LT', 'RT'))
        text = f'{bits:x} {" ".join(str(value) for value in self.sticks)} {lt} {rt}\n'
        with open(self.path + '.new', 'w') as out:
            out.write(text)
        os.replace(self.path + '.new', self.path)

    def step(self, step):
        word, _, value = step.partition(':')
        if word == 'wait':
            time.sleep(float(value))
        elif word == 'time':
            self.press = float(value)
        elif word == 'off':
            os.unlink(self.path)
        elif word in ('lstick', 'rstick'):
            x, y = (float(part) for part in value.split(','))
            at = 0 if word == 'lstick' else 2
            self.sticks[at:at + 2] = [round(x * 32767), round(-y * 32767)]
            self.write(())
        elif word in ('hold', 'free'):
            self.kept = set(value.split('+')) if value else set()
            self.write(())
        else:
            names = step.split('+')
            unknown = set(names) - set(BITS) - {'LT', 'RT'}
            if unknown:
                sys.exit(f'unknown step {step}')
            if len(names) > 1:
                self.write(names[:-1])
                time.sleep(self.press / 2)
            self.write(names)
            time.sleep(self.press)
            if len(names) > 1:
                self.write(names[:-1])
                time.sleep(self.press / 2)
            self.write(())
            time.sleep(self.press)


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    pad = Pad(sys.argv[1])
    for each in sys.argv[2:]:
        pad.step(each)
