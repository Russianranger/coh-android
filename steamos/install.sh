#!/usr/bin/env bash
# City of Heroes for SteamOS, first test package. In Desktop Mode, in Konsole:
#
#   curl -fsSL https://raw.githubusercontent.com/Russianranger/coh-android/steamos/steamos/install.sh | bash
#
# Fetches the package's own small files from this branch, checks each against
# files.json, and starts the installer (coh/setup.py). No sudo, nothing outside
# ~/coh-steamos but two icons. Running it again repairs or updates.
set -euo pipefail

main() {
    local base=${COH_BASE:-https://raw.githubusercontent.com/Russianranger/coh-android/steamos/steamos}
    local home=${COH_HOME:-$HOME/coh-steamos}
    if [ "$(id -u)" = 0 ]; then
        echo "Run this as the normal user (deck), without sudo."
        exit 1
    fi
    if ! command -v python3 > /dev/null; then
        echo "python3 is missing on this system."
        exit 1
    fi
    unset LD_PRELOAD LD_LIBRARY_PATH PYTHONHOME PYTHONPATH
    python3 - "$base" "$home" << 'PYTHON'
import hashlib
import http.client
import json
import os
import shutil
import sys
import time
import urllib.request

base, home = sys.argv[1:]
app, fresh = os.path.join(home, 'app'), os.path.join(home, 'app.new')


def read(name, tries=5):
    for attempt in range(1, tries + 1):
        try:
            request = urllib.request.Request(f'{base}/{name}', headers={'User-Agent': 'coh-steamos'})
            with urllib.request.urlopen(request, timeout=60) as answer:
                return answer.read()
        except (OSError, http.client.HTTPException) as error:
            if attempt == tries or getattr(error, 'code', None) == 404:
                sys.exit(f'{name} could not be downloaded: {error}')
            time.sleep(3 * attempt)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


files = json.loads(read('files.json'))['files']
shutil.rmtree(fresh, ignore_errors=True)
print('Fetching the package ...')
for name, pin in files.items():
    if name.startswith('/') or '..' in name.split('/'):
        sys.exit('files.json holds an unsafe name')
    raw = None
    try:
        with open(os.path.join(app, name), 'rb') as old:
            raw = old.read()
    except OSError:
        pass
    if raw is None or digest(raw) != pin['sha256']:
        raw = read(name)
        if digest(raw) != pin['sha256']:
            sys.exit(f'{name} is not the version files.json names. GitHub shows new files only after a few '
                     'minutes; run the same command again in five minutes.')
    target = os.path.join(fresh, name)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'wb') as out:
        out.write(raw)
shutil.rmtree(app, ignore_errors=True)
os.rename(fresh, app)
PYTHON
    COH_HOME="$home" PYTHONDONTWRITEBYTECODE=1 exec python3 "$home/app/run.py" install < /dev/null
}

main "$@"
