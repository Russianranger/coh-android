#!/usr/bin/env python3
"""The two animation files the server metrics build needs, without the 0.13.31 donor.

map_startup_inputs.py stages them together with the 0.13.31 APK, which it downloads from that
release. The release was removed in the cleanup of 2026-12-25, and the metrics build never read
that APK: it needs server-animations.pigg and server-animation-manifest.json, which are members
of the public asset pack (coh-assets-v1.0.0, the Base part) and are pinned in
map_startup_inputs.INPUTS. While a branch's cache of these inputs was warm nothing was
downloaded and nothing showed; a build with a cold cache (a new branch, or any branch after a
week without a build) stopped at the 0.13.31 download (run 51972055913, HTTP 404).

This stages only the two files, the same way and against the same pins, and keeps the cache
folder's layout (the Base part, or a payloads folder). map_startup_inputs.py is unchanged: older
tools and recorded evidence name its bytes.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import map_startup_inputs as published                     # noqa: E402

NAMES = ('server-animations.pigg', 'server-animation-manifest.json')
ASSET_RELEASE = 'coh-assets-v1.0.0'
VOLUME = 'COH-Assets-1.0.0-Base.zip'


def stage(output, cache):
    output, cache = Path(output), Path(cache)
    output.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    kept, missing = cache / 'payloads', []
    for name in NAMES:
        target, expected = output / name, published.INPUTS[name]
        if target.exists():
            published.checked(target, expected)
        elif (kept / name).exists():
            published.checked(kept / name, expected)
            shutil.copyfile(kept / name, target)
        else:
            missing.append(name)
    if missing:
        volume = cache / VOLUME
        published.download(published.RELEASE + ASSET_RELEASE + '/' + VOLUME, volume, published.BASE)
        with zipfile.ZipFile(volume) as archive:
            for name in missing:
                member = archive.getinfo('payloads/runtime/' + name)
                if member.is_dir() or member.flag_bits & 1 or member.file_size != published.INPUTS[name]['bytes']:
                    raise ValueError('Native asset volume member differs')
                with archive.open(member) as source, (output / name).open('xb') as destination:
                    shutil.copyfileobj(source, destination, 1024 * 1024)
                published.checked(output / name, published.INPUTS[name])
    receipt = {'format': 1, 'status': 'animation_inputs_staged', 'asset_release': ASSET_RELEASE,
               'base_volume': published.BASE, 'files': {name: published.INPUTS[name] for name in NAMES},
               'donor_apk_staged': False, 'assets_republished': False}
    (output / 'map-startup-inputs.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--cache', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(stage(args.output, args.cache), sort_keys=True))
