"""What the Deck does while the game runs, every two seconds: processor, graphics chip, memory, heat, power."""
import glob
import os
import threading
import time

PROGRAMS = {'game': 'CityOfHeroes.exe', 'zone servers': 'MapServer.exe', 'DbServer': 'DbServer.exe',
            'database': 'postgres', 'wineserver': 'wineserver'}
TICKS = os.sysconf('SC_CLK_TCK')


def number(path, scale=1.0):
    try:
        with open(path) as source:
            return int(source.read().split()[0]) * scale
    except (OSError, ValueError, IndexError):
        return None


def first(pattern, scale=1.0):
    for path in sorted(glob.glob(pattern)):
        value = number(path, scale)
        if value is not None:
            return value
    return None


def hwmon(name):
    for folder in sorted(glob.glob('/sys/class/hwmon/hwmon*')):
        try:
            with open(folder + '/name') as source:
                if source.read().strip() == name:
                    return folder
        except OSError:
            continue
    return None


def processor_ticks():
    """Processor time of each of the game's programs so far, and memory in use by each."""
    ticks, memory = dict.fromkeys(PROGRAMS, 0), dict.fromkeys(PROGRAMS, 0)
    page = os.sysconf('SC_PAGE_SIZE')
    mine = os.getuid()
    for entry in os.scandir('/proc'):
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != mine:
                continue
            with open(f'/proc/{entry.name}/cmdline', 'rb') as source:
                line = source.read().replace(b'\0', b' ').decode('utf-8', 'replace')
            label = next((key for key, word in PROGRAMS.items() if word in line.split(' -')[0]), None)
            if label is None:
                continue
            with open(f'/proc/{entry.name}/stat') as source:
                stat = source.read()
            fields = stat[stat.rindex(')') + 2:].split()
            ticks[label] += int(fields[11]) + int(fields[12])
            memory[label] = max(memory[label], int(fields[21]) * page) if label == 'database' else (
                memory[label] + int(fields[21]) * page)
        except (OSError, ValueError, IndexError):
            continue
    return ticks, memory


def machine_ticks():
    with open('/proc/stat') as source:
        values = [int(v) for v in source.readline().split()[1:]]
    return sum(values[:8]), values[3] + values[4]


def available_memory():
    with open('/proc/meminfo') as source:
        for line in source:
            if line.startswith('MemAvailable:'):
                return int(line.split()[1]) * 1024
    return None


def watts():
    direct = first('/sys/class/power_supply/BAT*/power_now', 1e-6)
    if direct is not None:
        return direct
    volts, amperes = (first(f'/sys/class/power_supply/BAT*/{name}_now', 1e-6) for name in ('voltage', 'current'))
    return volts * amperes if volts is not None and amperes is not None else None


class Sampler(threading.Thread):
    def __init__(self, path, every=2.0):
        super().__init__(daemon=True)
        self.path, self.every = path, every
        self.ended = threading.Event()
        self.rows = []
        self.graphics = hwmon('amdgpu')

    def run(self):
        ticks, _ = processor_ticks()
        whole, idle = machine_ticks()
        then = time.monotonic()
        with open(self.path, 'w', encoding='utf-8', buffering=1) as out:
            out.write('time,' + ','.join(f'{name} cpu %' for name in PROGRAMS) + ',all cpu %,gpu %,gpu MHz,chip C,'
                      'battery W,free memory MB,game memory MB,zone servers memory MB\n')
            while not self.ended.wait(self.every):
                now = time.monotonic()
                fresh, memory = processor_ticks()
                all_now, idle_now = machine_ticks()
                span = now - then
                row = {'time': time.strftime('%H:%M:%S')}
                for name in PROGRAMS:
                    row[name] = max(0.0, (fresh[name] - ticks[name]) / TICKS / span * 100)
                row['all'] = 100 * (1 - (idle_now - idle) / max(1, all_now - whole))
                row['gpu'] = first('/sys/class/drm/card*/device/gpu_busy_percent')
                row['gpu_mhz'] = number(self.graphics + '/freq1_input', 1e-6) if self.graphics else None
                row['heat'] = number(self.graphics + '/temp1_input', 1e-3) if self.graphics else None
                row['watts'] = watts()
                free = available_memory()
                row['free'] = free / 1e6 if free else None
                row['game_memory'] = memory['game'] / 1e6
                row['zone_memory'] = memory['zone servers'] / 1e6
                self.rows.append(row)
                out.write(','.join('' if value is None else value if isinstance(value, str) else f'{value:.1f}'
                                   for value in row.values()) + '\n')
                ticks, whole, idle, then = fresh, all_now, idle_now, now

    def finish(self):
        self.ended.set()
        self.join(timeout=5)
        return self.rows
