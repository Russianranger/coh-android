#!/usr/bin/env python3
"""Build and check hardware-renderer-a8xx.zip, the Turnip package for the Adreno 8xx.

The app's first driver package (hardware-renderer.zip, Adreno 740, Mesa 26.0.0) comes
unchanged from the 0.13.36 donor APK and stays the Thor's. This is a second package beside
it, for chips the first one's driver does not drive. It holds the same six members:

  libvulkan_freedreno.so              Turnip from the Mesa release pinned in lock.json, KGSL back end
  coh-vulkan-gpu-probe                coh-vulkan-gpu-probe-v2.c, built with the lock's chip list
  coh-gpu-probe.exe                   the donor package's Windows probe, byte for byte
  hardware-renderer-manifest.json     what the package is and the checksum of each member (format 2)
  hardware-renderer-build-input.json  how it was built
  THIRD_PARTY_NOTICES.md              Mesa's license texts

What a build can prove without the device: the sources are the pinned ones; both ELF files
are ARM64 and every library, symbol and symbol version they need is in the guest's exact
base system (../base-abi.json); the driver's device table holds an entry that matches each
accepted chip id; the probe is the production build. Nothing here says the driver draws
correctly on an Adreno 830: the manifest carries physical_hardware_validated false and
experimental true, and the app keeps Software as the default and the fallback.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
LOCK = HERE / 'lock.json'
ROLE = 'client_hardware_renderer'
INNER_MANIFEST = 'hardware-renderer-manifest.json'
INNER_RECEIPT = 'hardware-renderer-build-input.json'
OUTER_MANIFEST = 'client-gpu-runtime-a8xx-manifest.json'
DRIVER = 'libvulkan_freedreno.so'
VULKAN_PROBE = 'coh-vulkan-gpu-probe'
PE32_PROBE = 'coh-gpu-probe.exe'
NOTICES = 'THIRD_PARTY_NOTICES.md'
PROBE_PROTOCOL = 'COH_VULKAN_GPU_PROBE_V2'
MODES = {DRIVER: 0o644, VULKAN_PROBE: 0o755, PE32_PROBE: 0o644, INNER_RECEIPT: 0o644, NOTICES: 0o644}
MAX_MEMBER = 64 * 1024 * 1024
MAX_ARCHIVE = 64 * 1024 * 1024
MAX_DOWNLOAD = 96 * 1024 * 1024
RUN = r'https://github\.com/Russianranger/coh-android/actions/runs/[1-9][0-9]+'
ZIP_DATE = (2026, 12, 26, 0, 0, 0)
SOURCE_FILES = ('tools/android/gpu-runtime/a8xx/lock.json', 'tools/android/gpu-runtime/a8xx/Dockerfile',
                'tools/android/gpu-runtime/a8xx/build.py', 'tools/android/gpu-runtime/a8xx/package.py',
                'tools/android/gpu-runtime/a8xx/coh-vulkan-gpu-probe-v2.c',
                'tools/android/gpu-runtime/build.py', 'tools/android/gpu-runtime/base-abi.json',
                'android/runtime-lock.json')


class PackageError(Exception):
    pass


def require(value, message):
    if not value:
        raise PackageError(message)


def pin(data):
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def file_pin(path):
    return pin(Path(path).read_bytes())


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def base_packager():
    """The first package's packager, for its ELF reader and its check against the guest's base system."""
    path = ROOT / 'tools/android/interactive/package_client_gpu_runtime.py'
    spec = importlib.util.spec_from_file_location('coh_base_gpu_packager', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_lock(path=LOCK):
    lock = json.loads(Path(path).read_text())
    checksum = lambda value: value is None or re.fullmatch('[0-9a-f]{64}', str(value)) is not None
    require(lock.get('format') == 2 and re.fullmatch('[a-z0-9]{3,32}', str(lock.get('package')))
            and re.fullmatch(r'hardware-renderer-[a-z0-9]{2,16}\.zip', str(lock.get('archive')))
            and lock.get('platform') == 'linux-arm64-gnu-bookworm' and lock.get('driver') == 'turnip_kgsl'
            and lock.get('experimental') is True and isinstance(lock.get('gpu_family'), str),
            'lock.json is not a second-form GPU package lock')
    mesa = lock.get('mesa', {})
    require(re.fullmatch(r'[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}', str(mesa.get('version')))
            and mesa.get('url') == 'https://archive.mesa3d.org/mesa-%s.tar.xz' % mesa['version']
            and checksum(mesa.get('sha256')) and (mesa.get('bytes') is None or type(mesa['bytes']) is int),
            'lock.json must name a Mesa release on archive.mesa3d.org')
    require(chip_ids(lock), 'lock.json names no chip')
    probe = lock.get('pe32_probe', {})
    require(probe.get('name') == PE32_PROBE and type(probe.get('bytes')) is int and checksum(probe.get('sha256'))
            and probe['sha256'] and type(probe.get('from_apk', {}).get('release_asset_id')) is int,
            'lock.json must pin the Windows probe and the APK it is taken from')
    require('-Dfreedreno-kmds=kgsl' in lock.get('mesa_options', ()) and '-Dvulkan-drivers=freedreno' in lock['mesa_options'],
            'The packaged driver is Turnip with the KGSL back end only')
    return lock


def chip_ids(lock):
    texts = lock.get('kgsl_chip_ids')
    require(isinstance(texts, list) and texts and all(re.fullmatch('0x[0-9a-f]{8}', str(text)) for text in texts)
            and len(set(texts)) == len(texts), 'lock.json needs distinct KGSL chip ids written as 0x and eight hex digits')
    return [int(text, 16) for text in texts]


def driver_version(lock):
    major, minor, patch = (int(part) for part in lock['mesa']['version'].split('.'))
    return (major << 22) | (minor << 12) | patch


def pinned(lock):
    return re.fullmatch('[0-9a-f]{64}', str(lock['mesa'].get('sha256'))) is not None and type(lock['mesa'].get('bytes')) is int


def fetch(url, limit=MAX_DOWNLOAD):
    request = urllib.request.Request(url, headers={'User-Agent': 'coh-gpu-package-builder'})
    data = bytearray()
    with urllib.request.urlopen(request, timeout=120) as response:
        while block := response.read(1024 * 1024):
            data += block
            require(len(data) <= limit, 'Download exceeded its bound: ' + url)
    return bytes(data)


def discover(lock):
    """What the pinned Mesa URL serves now, and what the same site publishes as its checksum."""
    url = lock['mesa']['url']
    served = pin(fetch(url))
    published = None
    try:
        text = fetch(url + '.sha256sum', 4096).decode('ascii', 'replace')
        match = re.match(r'([0-9a-f]{64})\s', text)
        published = match.group(1) if match else None
    except Exception as failure:  # the site's own checksum file is a second reading, not a requirement
        published = 'unavailable: ' + type(failure).__name__
    result = {'url': url, 'served': served, 'published_sha256': published,
              'lock': {key: lock['mesa'].get(key) for key in ('bytes', 'sha256')},
              'lock_matches_served': {key: lock['mesa'].get(key) for key in ('bytes', 'sha256')} == served,
              'served_matches_published': published == served['sha256']}
    return result


def donor_probe(apk, lock):
    """The Windows probe out of the donor APK's own driver package, each step against its pin."""
    wanted = lock['pe32_probe']
    raw = Path(apk).read_bytes()
    require(pin(raw) == {key: wanted['from_apk'][key] for key in ('bytes', 'sha256')}, 'The donor APK differs from its pin')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        inner = archive.read(wanted['from_archive']['member'])
    require(pin(inner) == {key: wanted['from_archive'][key] for key in ('bytes', 'sha256')},
            'The donor APK\'s driver package differs from its pin')
    with zipfile.ZipFile(io.BytesIO(inner)) as archive:
        probe = archive.read(PE32_PROBE)
    require(pin(probe) == {key: wanted[key] for key in ('bytes', 'sha256')}, 'The Windows probe differs from its pin')
    return probe


def chip_table_evidence(driver, ids):
    """How often each accepted chip id stands in the driver as a 64-bit table value.

    Mesa matches a chip id exactly, with the last byte as a wildcard (0xff), or with the fuse
    bits 47..32 as a wildcard (0xffff): freedreno_dev_info.c. A driver whose table has none of
    these for a chip cannot name it, whatever else it can do.
    """
    found = {}
    for chip in ids:
        forms = {'exact': chip, 'any_patch': (chip & 0xffffff00) | 0xff,
                 'any_fuse': 0xffff00000000 | chip, 'any_fuse_any_patch': 0xffff00000000 | (chip & 0xffffff00) | 0xff}
        found['0x%08x' % chip] = {name: driver.count(value.to_bytes(8, 'little')) for name, value in forms.items()}
    return found


def binary_checks(directory, lock):
    base = base_packager()
    checks = base.binary_checks(directory)   # ARM64, the driver's entry point, the base system's ABI, probe markers
    driver = (Path(directory) / DRIVER).read_bytes()
    table = chip_table_evidence(driver, chip_ids(lock))
    missing = [chip for chip, counts in table.items() if not any(counts.values())]
    require(not missing, 'The built driver\'s device table has no entry for ' + ', '.join(missing))
    probe = (Path(directory) / VULKAN_PROBE).read_bytes()
    require((PROBE_PROTOCOL + ' ').encode() in probe, 'The native probe is not the second form')
    checks['chip_table'] = table
    return checks


def source_pins():
    return {name: file_pin(ROOT / name) for name in SOURCE_FILES}


def validate_container_receipt(receipt, lock):
    sources = receipt.get('source_archives', {})
    require(receipt.get('format') == 2 and receipt.get('architecture') == 'aarch64' and receipt.get('platform') == 'linux'
            and receipt.get('package') == lock['package'] and receipt.get('debian_image') == lock['debian_image']
            and receipt.get('mesa_options') == lock['mesa_options'] and receipt.get('probe_source') == lock['probe_source']
            and receipt.get('probe_source_sha256') == file_pin(HERE / lock['probe_source'])['sha256']
            and receipt.get('kgsl_chip_ids') == chip_ids(lock) and receipt.get('driver_version') == driver_version(lock)
            and receipt.get('hardware_execution_validated') is False and receipt.get('performance_validated') is False
            and isinstance(receipt.get('compiler'), str) and receipt['compiler'].startswith('cc (Debian 12.')
            and isinstance(receipt.get('dpkg_packages'), list) and receipt['dpkg_packages']
            and receipt.get('build_tools', {}).get('meson') == lock['meson']
            and receipt['build_tools'].get('cmake') == 'cmake version ' + lock['cmake'],
            'The container build is not the one lock.json describes')
    require(set(sources) == {'mesa', 'glslang'}, 'The build used other source archives than the two pinned ones')
    for name in sources:
        require(sources[name].get('url') == lock[name]['url'] and sources[name].get('sha256') == lock[name]['sha256']
                and type(sources[name].get('bytes')) is int and sources[name]['bytes'] > 0
                and (lock[name].get('bytes') is None or sources[name]['bytes'] == lock[name]['bytes']),
                'A source archive differs from its pin: ' + name)
    evidence = receipt.get('mesa_source_evidence', {})
    require(evidence.get('VERSION') == lock['mesa']['version'], 'The Mesa source says another version than the lock')
    devices = evidence.get('src/freedreno/common/freedreno_devices.py', {})
    require(devices.get('present') is True and isinstance(devices.get('lines'), list),
            'The Mesa source has no device table to read')


def inner_manifest(lock, contents, commit, run_url):
    return {'format': 2, 'role': ROLE, 'package': lock['package'], 'gpu_family': lock['gpu_family'],
            'kgsl_chip_ids': chip_ids(lock), 'experimental': True, 'repository_commit': commit, 'run_url': run_url,
            'mesa_version': lock['mesa']['version'], 'mesa_source_sha256': lock['mesa']['sha256'],
            'driver_version': driver_version(lock), 'platform': lock['platform'], 'driver': lock['driver'],
            'probe_protocol': PROBE_PROTOCOL,
            'files': {name: dict(pin(contents[name]), mode=mode) for name, mode in MODES.items()},
            'software_default': True, 'physical_hardware_validated': False}


def write_archive(path, contents):
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(contents):
            entry = zipfile.ZipInfo(name, ZIP_DATE)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | MODES.get(name, 0o644)) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, contents[name])


def archive_contents(path):
    require(0 < Path(path).stat().st_size <= MAX_ARCHIVE, 'The package is empty or too large')
    contents = {}
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        require(len(entries) == 6 and {entry.filename for entry in entries} == {*MODES, INNER_MANIFEST},
                'The package must hold exactly its six members')
        for entry in entries:
            mode = entry.external_attr >> 16
            require(entry.create_system == 3 and stat.S_IFMT(mode) == stat.S_IFREG
                    and stat.S_IMODE(mode) == MODES.get(entry.filename, 0o644) and not entry.flag_bits & 1
                    and 0 < entry.file_size <= MAX_MEMBER, 'Unsafe package member: ' + entry.filename)
            contents[entry.filename] = archive.read(entry)
    return contents


def package(directory, output, lock, commit, run_url, probe):
    """directory: what the container left in /out. output: a fresh folder for the package."""
    directory, output = Path(directory), Path(output)
    require(re.fullmatch('[0-9a-f]{40}', commit or '') and re.fullmatch(RUN, run_url or ''),
            'The exact commit and run that build the package are required')
    require(pinned(lock), 'lock.json has no checksum for Mesa yet')
    require(not output.exists(), 'A fresh output folder is required')
    container = json.loads((directory / 'container-build.json').read_text())
    validate_container_receipt(container, lock)
    require(pin(probe) == {key: lock['pe32_probe'][key] for key in ('bytes', 'sha256')}, 'The Windows probe differs from its pin')
    with tempfile.TemporaryDirectory(prefix='coh-a8xx-package-') as temporary:
        staged = Path(temporary)
        for name in (DRIVER, VULKAN_PROBE, NOTICES):
            source = directory / name
            require(source.is_file() and not source.is_symlink(), 'The container build left no ' + name)
            shutil.copyfile(source, staged / name)
        (staged / PE32_PROBE).write_bytes(probe)
        checks = binary_checks(staged, lock)
        contents = {name: (staged / name).read_bytes() for name in (DRIVER, VULKAN_PROBE, PE32_PROBE, NOTICES)}
    receipt = {'format': 2, 'role': 'client_hardware_renderer_build_input', 'package': lock['package'],
               'repository_commit': commit, 'run_url': run_url, 'source_files': source_pins(), 'lock': lock,
               'base_abi': file_pin(ROOT / 'tools/android/gpu-runtime/base-abi.json'),
               'container_build': container, 'binary_checks': checks,
               'windows_probe': dict(lock['pe32_probe'], reused_from_the_first_package=True)}
    contents[INNER_RECEIPT] = encoded(receipt)
    inner = inner_manifest(lock, contents, commit, run_url)
    contents[INNER_MANIFEST] = encoded(inner)
    output.mkdir(parents=True)
    write_archive(output / lock['archive'], contents)
    outer = {'format': 2, 'role': ROLE, 'package': lock['package'], 'repository_commit': commit, 'run_url': run_url,
             'files': {lock['archive']: file_pin(output / lock['archive'])}, 'hardware_manifest': inner,
             'physical_hardware_validated': False, 'physical_performance_validated': False}
    (output / OUTER_MANIFEST).write_bytes(encoded(outer))
    return verify(output, lock, commit)


def verify(directory, lock, commit):
    """Re-derive everything checkable from the package folder alone."""
    directory = Path(directory)
    require({path.name for path in directory.iterdir()} == {lock['archive'], OUTER_MANIFEST}
            and all(path.is_file() and not path.is_symlink() for path in directory.iterdir()),
            'The package folder holds something else than the archive and its manifest')
    outer = json.loads((directory / OUTER_MANIFEST).read_text())
    contents = archive_contents(directory / lock['archive'])
    inner = json.loads(contents[INNER_MANIFEST])
    receipt = json.loads(contents[INNER_RECEIPT])
    require(inner == inner_manifest(lock, contents, commit, inner.get('run_url')) and re.fullmatch(RUN, str(inner.get('run_url'))),
            'The package\'s manifest does not describe its members')
    require(receipt.get('format') == 2 and receipt.get('repository_commit') == commit and receipt.get('lock') == lock
            and receipt.get('run_url') == inner['run_url'] and receipt.get('source_files') == source_pins(),
            'The package was built from other sources than this checkout')
    validate_container_receipt(receipt.get('container_build', {}), lock)
    with tempfile.TemporaryDirectory(prefix='coh-a8xx-verify-') as temporary:
        for name in (DRIVER, VULKAN_PROBE, PE32_PROBE):
            (Path(temporary) / name).write_bytes(contents[name])
        require(receipt.get('binary_checks') == binary_checks(temporary, lock), 'The binaries no longer pass the recorded checks')
    require(outer == {'format': 2, 'role': ROLE, 'package': lock['package'], 'repository_commit': commit,
                      'run_url': inner['run_url'], 'files': {lock['archive']: file_pin(directory / lock['archive'])},
                      'hardware_manifest': inner, 'physical_hardware_validated': False,
                      'physical_performance_validated': False}, 'The outer manifest does not describe the archive')
    return outer


def docker_build(target, tag):
    subprocess.run(['docker', 'build', '--platform', 'linux/arm64', '--target', target, '-f', str(HERE / 'Dockerfile'),
                    '-t', tag, str(ROOT)], check=True)


def docker_copy(tag, inside, destination):
    container = subprocess.check_output(['docker', 'create', tag], text=True).strip()
    try:
        subprocess.run(['docker', 'cp', container + ':' + inside + '/.', str(destination)], check=True)
    finally:
        subprocess.run(['docker', 'rm', '-f', container], check=True, stdout=subprocess.DEVNULL)


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('discover')
    build = sub.add_parser('build')
    build.add_argument('--output', type=Path, required=True)
    build.add_argument('--repository-commit', required=True)
    build.add_argument('--run-url', required=True)
    build.add_argument('--donor-apk', type=Path, required=True)
    shim = sub.add_parser('shim')
    shim.add_argument('--output', type=Path, required=True)
    check = sub.add_parser('verify')
    check.add_argument('--directory', type=Path, required=True)
    check.add_argument('--repository-commit', required=True)
    args = parser.parse_args(argv)
    lock = load_lock()
    if args.command == 'discover':
        result = discover(lock)
        print('MESA_SOURCE_DISCOVERY ' + json.dumps(result, sort_keys=True))
        return 0 if result['lock_matches_served'] else 3
    if args.command == 'build':
        probe = donor_probe(args.donor_apk, lock)
        tag = 'coh-gpu-a8xx:' + args.repository_commit
        docker_build('package', tag)
        with tempfile.TemporaryDirectory(prefix='coh-a8xx-container-') as temporary:
            docker_copy(tag, '/out', temporary)
            outer = package(temporary, args.output, lock, args.repository_commit, args.run_url, probe)
        print('GPU_PACKAGE ' + json.dumps({'archive': lock['archive'], **outer['files'][lock['archive']],
                                            'mesa_version': lock['mesa']['version'],
                                            'chip_table': json.loads(archive_contents(args.output / lock['archive'])[INNER_RECEIPT])
                                            ['binary_checks']['chip_table']}, sort_keys=True))
        return 0
    if args.command == 'shim':
        tag = 'coh-gpu-a8xx-shim:local'
        docker_build('shim', tag)
        args.output.mkdir(parents=True)
        docker_copy(tag, '/out-shim', args.output)
        return 0
    verify(args.directory, lock, args.repository_commit)
    print('GPU_PACKAGE_VERIFIED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
