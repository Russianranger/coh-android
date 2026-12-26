"""The result in plain words, and one file to send."""
import json
import os
import platform
import re
import zipfile
from pathlib import Path

from . import VERSION
from .common import SAVES, read_json, seconds

RATE = re.compile(r'(?m)^ARMPORT_FRAME_RATE_V1 fps=([\d.]+) frames=(\d+) seconds=([\d.]+) maxfps=(-?\d+)')
TIMES = re.compile(r'(?m)^COH_FRAME_TIMES_V1 world=([01]) frames=(\d+) longest_ms=([\d.]+) '
                   r'pos=(-?\d+),(-?\d+),(-?\d+) ms=([\d:,]*)$')
SETTLING = 2  # windows of 5 s after entering the zone, while its pictures still load


def windows(text):
    """The game's 5-second windows in order: each rate line with the frame times that follow it."""
    found, rate = [], None
    for line in text.replace('\r', '').split('\n'):
        if match := RATE.match(line):
            rate = {'fps': float(match[1]), 'frames': int(match[2]), 'seconds': float(match[3])}
        elif (match := TIMES.match(line)) and rate is not None:
            counts = {int(ms): int(count) for ms, count in
                      (pair.split(':') for pair in match[7].split(',') if pair)}
            found.append(dict(rate, world=match[1] == '1', longest_ms=float(match[3]),
                              place=tuple(int(match[i]) for i in (4, 5, 6)), counts=counts))
            rate = None
    return found


def frame_summary(found):
    """Numbers over the time a hero was in the zone, without its first ten seconds. None without such time."""
    counted, run = [], 0
    for window in found:
        run = run + 1 if window['world'] else 0
        if run > SETTLING:
            counted.append(window)
    if not counted:
        return None
    frames = sum(w['frames'] for w in counted)
    span = sum(w['seconds'] for w in counted)
    counts = {}
    for window in counted:
        for ms, count in window['counts'].items():
            counts[ms] = counts.get(ms, 0) + count
    whole = sum(counts.values())
    left, slow_ms = whole * 0.01, 0
    for ms in sorted(counts, reverse=True):
        left -= counts[ms]
        if left < 0:
            slow_ms = ms + 1
            break
    longest = max(w['longest_ms'] for w in counted)
    if slow_ms > 200:  # the last bucket holds everything of 200 ms and over
        slow_ms = longest
    slowest = min(counted, key=lambda w: w['fps'])
    return {'seconds': round(span, 1), 'frames': frames, 'average_fps': round(frames / span, 1),
            'slowest_5s_fps': round(slowest['fps'], 1), 'slowest_5s_place': slowest['place'],
            'one_percent_low_fps': round(1000 / slow_ms, 1) if slow_ms else None,
            'frames_in_time_percent': round(100 * sum(c for ms, c in counts.items() if ms <= 16) / max(1, whole), 2),
            'windows_at_60_percent': round(100 * sum(w['fps'] >= 59.5 for w in counted) / len(counted), 1),
            'longest_frame_ms': longest}


def verdict(summary, cap):
    if summary is None:
        return 'No frame rate: no hero was in Atlas Park for longer than ten seconds.'
    share, steady = summary['windows_at_60_percent'], summary['frames_in_time_percent']
    if share == 100 and steady >= 99:
        return '60 fps: yes, the whole time.' + ('' if cap else ' There is room above it.')
    if share >= 95:
        return f'60 fps: nearly always ({share:g}% of the time).'
    if share >= 50:
        return f'60 fps: only part of the time ({share:g}%).'
    return f'60 fps: no ({share:g}% of the time).'


def middle(rows, key):
    values = sorted(row[key] for row in rows if row.get(key) is not None)
    return values[len(values) // 2] if values else None


def machine():
    def read(path):
        try:
            return Path(path).read_text(encoding='utf-8', errors='replace').strip()
        except OSError:
            return ''
    release = dict(line.split('=', 1) for line in read('/etc/os-release').splitlines() if '=' in line)
    chip = re.search(r'model name\s*:\s*(.+)', read('/proc/cpuinfo'))
    return {'system': release.get('PRETTY_NAME', '?').strip('"') + ' ' + release.get('VERSION_ID', '').strip('"')
            + (' (' + release['BUILD_ID'].strip('"') + ')' if 'BUILD_ID' in release else ''),
            'kernel': platform.release(), 'model': read('/sys/class/dmi/id/product_name') or '?',
            'processor': chip[1] if chip else '?', 'python': platform.python_version(),
            'desktop': ' '.join(filter(None, (os.environ.get('XDG_CURRENT_DESKTOP'), os.environ.get('XDG_SESSION_TYPE'))))}


def renderer(text):
    """The graphics driver, in the game's own words."""
    match = re.search(r'(?im)^.*?(?:GL_RENDERER|Renderer|Video card)\s*[:=]\s*(.+)$', text)
    return match[1].strip()[:160] if match else None


def compose(result):
    """The text the person reads."""
    lines = [f'City of Heroes on SteamOS, {VERSION}, {result["time"]}', '']
    lines.append(verdict(result['frames'], result['options']['fps_cap']))
    f = result['frames']
    if f:
        lines += ['', f'  measured for        {seconds(f["seconds"])} in Atlas Park',
                  f'  average             {f["average_fps"]:g} fps',
                  f'  slowest 5 seconds   {f["slowest_5s_fps"]:g} fps (at {", ".join(map(str, f["slowest_5s_place"]))})',
                  f'  1% low              {f["one_percent_low_fps"]:g} fps',
                  f'  frames in time      {f["frames_in_time_percent"]:g}% took under 17 ms',
                  f'  longest frame       {f["longest_frame_ms"]:g} ms']
    use = result['use']
    if use:
        lines += ['', '  typical load while playing (100% = one of the eight processor threads)']
        lines.append('  ' + ', '.join(f'{name} {use[name]:.0f}%' for name in
                                      ('game', 'zone server', 'DbServer', 'database', 'wineserver')
                                      if use.get(name) is not None))
        extra = [f'graphics chip {use["gpu"]:.0f}%' if use.get('gpu') is not None else None,
                 f'{use["heat"]:.0f} °C' if use.get('heat') is not None else None,
                 f'{use["watts"]:.0f} W from the battery' if use.get('watts') else None,
                 f'at least {use["least_free"] / 1000:.1f} GB memory free' if use.get('least_free') else None]
        lines.append('  ' + ', '.join(filter(None, extra)))
    lines += ['', '  start: ' + ', '.join(f'{name} {value:.0f} s' for name, value in result['start'].items())]
    options = result['options']
    lines.append(f'  settings: {options["screen"]}{" full screen" if options["full_screen"] else " window"}, '
                 f'{"all effects" if options["effects"] else "the Thor app’s graphics settings"}, '
                 f'{"cap " + str(options["fps_cap"]) if options["fps_cap"] else "no cap"}')
    lines.append(f'  saved: {"yes" if result["saved"] else "NOT CONFIRMED"}'
                 + (f' ({", ".join(result["heroes"])})' if result['heroes'] else ''))
    if result['problem']:
        lines += ['', '  problem: ' + result['problem']]
    m = result['machine']
    lines += ['', f'  {m["model"]}, {m["system"]}, Linux {m["kernel"]}, {m["desktop"]}',
              f'  graphics: {result["renderer"] or "not named in the log"}']
    return '\n'.join(lines) + '\n'


def loads(rows):
    """Typical load over the samples in which the game was at work."""
    busy = [row for row in rows if row['game'] > 5]
    if not busy:
        return None
    busy = busy[len(busy) // 4:]  # the first part is loading
    use = {key: middle(busy, key) for key in ('game', 'zone server', 'DbServer', 'database', 'wineserver', 'all',
                                              'gpu', 'gpu_mhz', 'heat', 'watts')}
    free = [row['free'] for row in rows if row.get('free')]
    use['least_free'] = min(free) if free else None
    return use


def bundle(folder, result, desktop):
    """One zip file with the report and the logs, without the database password."""
    (folder / 'report.txt').write_text(compose(result), encoding='utf-8')
    (folder / 'report.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    secret = (read_json(SAVES / 'secret.json', {}) or {}).get('database') or '\0'
    target = desktop / f'coh-report-{folder.name}.zip'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as out:
        for path in sorted(folder.iterdir()):
            if path.is_file():
                raw = path.read_bytes()
                if len(raw) > 24 * 1024 * 1024:
                    raw = raw[:4 * 1024 * 1024] + b'\n[...]\n' + raw[-20 * 1024 * 1024:]
                out.writestr(f'{folder.name}/{path.name}', raw.replace(secret.encode(), b'[password]'))
    return target
