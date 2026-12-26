"""Downloads: resumed after a break, checked by size and SHA-256, kept for the next version."""
import http.client
import os
import time
import urllib.error
import urllib.request

from .common import APP, DOWNLOADS, Problem, note, progress, say, sha256, size

ATTEMPTS = 8


def path_of(pin):
    """A download's place; the PC client is a part of the package itself."""
    return APP / pin['path'] if 'path' in pin else DOWNLOADS / pin['file']


def present(pin):
    """The whole, checked file is here. The check is remembered beside it by size and time."""
    path = path_of(pin)
    if not path.is_file() or path.stat().st_size != pin['bytes']:
        return False
    seal = path.with_name(path.name + '.ok')
    stamp = f"{pin['sha256']} {path.stat().st_size} {path.stat().st_mtime_ns}"
    if seal.is_file() and seal.read_text() == stamp:
        return True
    if sha256(path, lambda done: progress(f"  checking {path.name}  {done * 100 // pin['bytes']}%")) != pin['sha256']:
        return False
    seal.write_text(stamp)
    return True


def get(pin, label):
    path = path_of(pin)
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    if present(pin):
        progress(f"  {label}: here already", last=True)
        return path
    if 'path' in pin:
        raise Problem(f'{label} is damaged. Run the command that installs the package again.')
    if path.exists():
        # Not what it should be: a partial copy goes on, anything else starts over.
        if path.stat().st_size < pin['bytes'] and not path_part(path).exists():
            os.replace(path, path_part(path))
        else:
            path.unlink()
    part = path_part(path)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            receive(pin, part, label)
            break
        except (OSError, urllib.error.URLError, http.client.HTTPException, ValueError) as error:
            note(f"{pin['file']}: attempt {attempt}: {error}")
            if getattr(error, 'code', None) in (401, 403, 404, 410):
                raise Problem(f"{label} is no longer at its address ({error}). "
                              'Send the report; the package needs a new address.') from error
            if attempt == ATTEMPTS:
                raise Problem(f"{label} could not be downloaded: {error}. Check the connection "
                              'and run the installer again; it goes on where it stopped.') from error
            wait = min(60, 3 * attempt)
            progress(f"  {label}: the connection broke, trying again in {wait} s", last=True)
            time.sleep(wait)
    if sha256(part, lambda done: progress(f"  {label}: checking {done * 100 // pin['bytes']}%")) != pin['sha256']:
        part.unlink()
        raise Problem(f'{label} arrived damaged. Run the installer again to fetch it once more.')
    os.replace(part, path)
    path.with_name(path.name + '.ok').write_text(
        f"{pin['sha256']} {path.stat().st_size} {path.stat().st_mtime_ns}")
    progress(f"  {label}: {size(pin['bytes'])}", last=True)
    return path


def path_part(path):
    return path.with_name(path.name + '.part')


def receive(pin, part, label):
    have = part.stat().st_size if part.exists() else 0
    if have > pin['bytes']:
        part.unlink()
        have = 0
    if have == pin['bytes']:
        return
    request = urllib.request.Request(pin['url'], headers={'User-Agent': 'coh-steamos'})
    if have:
        request.add_header('Range', f'bytes={have}-')
    with urllib.request.urlopen(request, timeout=60) as answer:
        if have and answer.status != 206:
            have = 0  # the server sent the whole file again
        started, base = time.monotonic(), have
        with open(part, 'ab' if have else 'wb') as out:
            while block := answer.read(1024 * 1024):
                out.write(block)
                have += len(block)
                if have > pin['bytes']:
                    raise ValueError('more bytes than expected')
                rate = (have - base) / max(0.5, time.monotonic() - started)
                progress(f"  {label}: {size(have)} of {size(pin['bytes'])}  {size(rate)}/s")
    if have < pin['bytes']:
        raise ValueError(f'the connection closed after {have} of {pin["bytes"]} bytes')


def total_missing(chosen):
    """Bytes still to download, for the message before the start."""
    missing = 0
    for pin in chosen:
        path = path_of(pin)
        if path.is_file() and path.stat().st_size == pin['bytes']:
            continue
        part = path_part(path)
        missing += pin['bytes'] - (part.stat().st_size if part.is_file() else 0)
    return max(0, missing)


def announce(chosen):
    missing = total_missing(chosen)
    if missing:
        say(f'Downloading {size(missing)}. A break in the connection is no problem; it goes on where it stopped.')
    else:
        say('Everything is downloaded already; checking it.')
