"""The result in plain words, and one file to send."""
import json
import os
import platform
import re
import zipfile
from pathlib import Path

from . import VERSION
from .common import SAVES, read_json, remove_tree, seconds
from .zones import title_of

RATE = re.compile(r'(?m)^ARMPORT_FRAME_RATE_V1 fps=([\d.]+) frames=(\d+) seconds=([\d.]+) maxfps=(-?\d+)')
TIMES = re.compile(r'(?m)^COH_FRAME_TIMES_V1 world=([01]) frames=(\d+) longest_ms=([\d.]+) '
                   r'pos=(-?\d+),(-?\d+),(-?\d+) ms=([\d:,]*)$')
LOADING = re.compile(r'(?m)^ArmPort zone: \d+ map\.start (\S*)')  # no name: a base
SLEPT = re.compile(r'(?m)^COH_SLEEP_V1 seconds=(\d+)')  # client patch 0004
SETTLING = 2  # windows of 5 s after entering the zone, while its pictures still load
FREE, SYNCED = 17, 25  # ms a frame may take at 60 fps: on its own, and when it waits for a 60 Hz screen (no picture missed)


def windows(text):
    """The game's 5-second windows in order: each rate line with the frame times that follow it, and the map."""
    found, rate, place, slept = [], None, None, False
    for line in text.replace('\r', '').split('\n'):
        if match := LOADING.match(line):
            place = match[1]
        elif SLEPT.match(line):
            slept = True  # the window it is in has hours of sleep in it: no more in the world than a loading screen
        elif match := RATE.match(line):
            rate = {'fps': float(match[1]), 'frames': int(match[2]), 'seconds': float(match[3])}
        elif (match := TIMES.match(line)) and rate is not None:
            counts = {int(ms): int(count) for ms, count in
                      (pair.split(':') for pair in match[7].split(',') if pair)}
            found.append(dict(rate, world=match[1] == '1' and not slept, longest_ms=float(match[3]), map=place,
                              place=tuple(int(match[i]) for i in (4, 5, 6)), counts=counts))
            rate, slept = None, False
    return found


def naps(text):
    """How long the Deck was asleep, each time it was. Seconds without a frame are a loading screen."""
    return [int(slept) for slept in SLEPT.findall(text) if int(slept) >= 60]


def settled(found):
    """The windows in which a hero was in a map, without the first ten seconds of each visit."""
    counted, run = [], 0
    for window in found:
        run = run + 1 if window['world'] else 0
        if run > SETTLING:
            counted.append(window)
    return counted


def frame_summary(found, limit=FREE):
    """Numbers over the settled time in all maps. None without such time."""
    return numbers(settled(found), limit)


def places(found, limit=FREE):
    """The same numbers for each map on its own, in the order of the first visit."""
    maps = {}
    for window in settled(found):
        maps.setdefault(window['map'], []).append(window)
    return [dict(numbers(windows_there, limit), map=name) for name, windows_there in maps.items()]


def numbers(counted, limit):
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
            'slowest_5s_map': slowest['map'],
            'one_percent_low_fps': round(1000 / slow_ms, 1) if slow_ms else None,
            'frames_in_time_percent': round(100 * sum(c for ms, c in counts.items() if ms < limit) / max(1, whole), 2),
            'in_time_ms': limit,
            'windows_at_60_percent': round(100 * sum(w['fps'] >= 59.5 for w in counted) / len(counted), 1),
            'longest_frame_ms': longest}


def verdict(summary, capped):
    if summary is None:
        return 'No frame rate: no hero was in a zone for longer than ten seconds.'
    share, steady = summary['windows_at_60_percent'], summary['frames_in_time_percent']
    if share == 100 and steady >= 99:
        return '60 fps: yes, the whole time.' + ('' if capped else ' There is room above it.')
    if share >= 95:
        return f'60 fps: nearly always ({share:g}% of the time).'
    if share >= 50:
        return f'60 fps: only part of the time ({share:g}%).'
    return f'60 fps: no ({share:g}% of the time).'


def middle(rows, key):
    values = sorted(row[key] for row in rows if row.get(key) is not None)
    return values[len(values) // 2] if values else None


def place_name(map_name):
    """What the game calls a map; a mission with its file, to find it again."""
    if map_name is None:
        return 'unknown place'
    if not map_name:
        return 'supergroup base'
    if 'missions/' in map_name.replace('\\', '/').lower():
        return 'mission ' + re.sub(r'(?i).*[\\/]|\.txt$', '', map_name)
    return title_of(map_name)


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
            'desktop': ' '.join(filter(None, (os.environ.get('XDG_CURRENT_DESKTOP'), os.environ.get('XDG_SESSION_TYPE')))),
            'steam': 'SteamGameId' in os.environ,
            # What Steam says about controllers: whether it makes one for the game, and which ones it keeps from it.
            'steam_input': {name: value[:300] for name, value in sorted(os.environ.items())
                            if name.startswith('SDL_') or name in ('EnableConfiguratorSupport', 'SteamVirtualGamepadInfo')}}


def controllers():
    """The game controllers this system knows, as [name, vendor:product]. Steam's own for a game is 28de:11ff."""
    try:
        blocks = Path('/proc/bus/input/devices').read_text(encoding='utf-8', errors='replace').split('\n\n')
    except OSError:
        return []
    found = []
    for block in blocks:
        name = re.search(r'(?m)^N: Name="(.*)"$', block)
        number = re.search(r'(?m)^I: .*?Vendor=(\w+) Product=(\w+)', block)
        if name and number and re.search(r'(?m)^H: Handlers=.*\bjs\d+', block):
            found.append([name[1], f'{number[1]}:{number[2]}'])
    return found


def pad(text):
    """What became of a controller in the game (COH_PAD_V1): 'used', 'connected', 'none' or None for a game without the layer."""
    lines = re.findall(r'(?m)^COH_PAD_V1 (.+?)\r?$', text)
    if 'first input' in lines:
        return 'used'
    if 'controller connected' in lines:
        return 'connected'
    return 'none' if 'no controller yet' in lines or 'no XInput on this system' in lines else None


def alerts(text):
    """What the game would have shown in a window of Windows (it goes to the log, -nopopups): each once, the first few."""
    found = [line.strip()[:200] for line in re.findall(r'(?m)^winMsgAlert: (.+?)\r?$', text)]
    return list(dict.fromkeys(found))[:5]


PADS = {'used': 'used', 'none': 'none reached the game',
        'connected': 'connected, but nothing was pressed (in Steam the layout must be one for a gamepad)'}


def renderer(text):
    """The graphics driver, in the game's own words."""
    match = re.search(r'(?im)^.*?(?:GL_RENDERER|Renderer|Video card)\s*[:=]\s*(.+)$', text)
    return match[1].strip()[:160] if match else None


def compose(result):
    """The text the person reads."""
    lines = [f'City of Heroes on SteamOS, {VERSION}, {result["time"]}', '']
    options = result['options']
    lines.append(verdict(result['frames'], options['fps_cap'] or options.get('vsync')))
    f = result['frames']
    if f:
        lines += ['', f'  measured for        {seconds(f["seconds"])}',
                  f'  average             {f["average_fps"]:g} fps',
                  f'  slowest 5 seconds   {f["slowest_5s_fps"]:g} fps ({place_name(f["slowest_5s_map"])}, at '
                  f'{", ".join(map(str, f["slowest_5s_place"]))})',
                  f'  1% low              {f["one_percent_low_fps"]:g} fps',
                  f'  frames in time      {f["frames_in_time_percent"]:g}% took under {f["in_time_ms"]} ms',
                  f'  longest frame       {f["longest_frame_ms"]:g} ms']
    if len(result.get('places') or ()) > 1:
        lines += ['', '  by place']
        lines += [f'    {place_name(p["map"]):<26} {p["average_fps"]:6g} fps, at 60 for {p["windows_at_60_percent"]:g}% '
                  f'of {seconds(p["seconds"])}' for p in result['places'][:20]]
    opened = result.get('zones') or []
    if opened:
        shown = [f'{zone["title"]} {zone["seconds"]:g} s' for zone in opened[:20]]
        lines += ['', '  places opened: ' + ', '.join(shown)
                  + (f' and {len(opened) - 20} more' if len(opened) > 20 else '')]
    use = result['use']
    if use:
        lines += ['', '  typical load while playing (100% = one of the eight processor threads)']
        lines.append('  ' + ', '.join(f'{name} {use[name]:.0f}%' for name in
                                      ('game', 'zone servers', 'DbServer', 'database', 'wineserver')
                                      if use.get(name) is not None))
        extra = [f'graphics chip {use["gpu"]:.0f}%' if use.get('gpu') is not None else None,
                 f'{use["heat"]:.0f} °C' if use.get('heat') is not None else None,
                 f'{use["watts"]:.0f} W from the battery' if use.get('watts') else None,
                 f'at least {use["least_free"] / 1000:.1f} GB memory free' if use.get('least_free') else None]
        lines.append('  ' + ', '.join(filter(None, extra)))
    if asleep := result.get('asleep'):
        lines += ['', f'  asleep: {len(asleep)} time{"s" if len(asleep) > 1 else ""}, {seconds(sum(asleep))} in all']
    lines += ['', '  start: ' + ', '.join(f'{name} after {value:.0f} s' for name, value in result['start'].items())]
    lines.append(f'  settings: {options["screen"]}{" full screen" if options["full_screen"] else " window"}, '
                 f'{"all effects" if options["effects"] else "the Thor app’s graphics settings"}, '
                 f'{"cap " + str(options["fps_cap"]) if options["fps_cap"] else "no cap"}'
                 f'{", waits for the screen" if options.get("vsync") else ""}')
    lines.append(f'  saved: {"yes" if result["saved"] else "NOT CONFIRMED"}'
                 + (f' ({", ".join(result["heroes"])})' if result['heroes'] else ''))
    if result['problem']:
        lines += ['', '  problem: ' + result['problem']]
    if result.get('trouble'):
        lines += ['', *('  went wrong: ' + sentence for sentence in result['trouble'][:12])]
    m = result['machine']
    known = ', '.join(f'{name} {number}' for name, number in result.get('controllers') or ())
    if options.get('extras'):
        lines.append(f'  extras: {", ".join(options["extras"])}')
        lines += [f'  auction house: {line}' for line in result.get('market') or () if line.startswith('off')]
    if result.get('pad'):
        lines += ['', f'  controller: {PADS[result["pad"]]}; this system has {known or "no controller"}']
    lines += ['', f'  {m["model"]}, {m["system"]}, Linux {m["kernel"]}, {m["desktop"]}{", from Steam" if m.get("steam") else ""}',
              f'  graphics: {result["renderer"] or "not named in the log"}']
    return '\n'.join(lines) + '\n'


def loads(rows):
    """Typical load over the samples in which the game was at work."""
    busy = [row for row in rows if row['game'] > 5]
    if not busy:
        return None
    busy = busy[len(busy) // 4:]  # the first part is loading
    use = {key: middle(busy, key) for key in ('game', 'zone servers', 'DbServer', 'database', 'wineserver', 'all',
                                              'gpu', 'gpu_mhz', 'heat', 'watts')}
    free = [row['free'] for row in rows if row.get('free')]
    use['least_free'] = min(free) if free else None
    return use


def tidy(logs, desktop, sessions=20, reports=5):
    """The newest logs and reports stay; older ones of ours go, or an evening player's desktop fills up."""
    for folder, pattern, keep in ((logs, r'\d{8}-\d{6}', sessions), (desktop, r'coh-report-\d{8}-\d{6}\.zip', reports)):
        ours = sorted(path for path in folder.iterdir() if re.fullmatch(pattern, path.name) and not path.is_symlink())
        for path in ours[:-keep]:
            if path.is_dir():
                remove_tree(path)
            else:
                path.unlink(missing_ok=True)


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
