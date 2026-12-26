#!/usr/bin/env python3
"""Inside the pinned Bookworm image: build the KGSL Turnip named in lock.json and its probe.

The Adreno 740 package was built by ../build.py from ../lock.json and is not touched by this
file; `download` and `unpack` are taken from there unchanged. What is different here:

- the Mesa version, the accepted KGSL chip ids and the build options come from this
  folder's lock.json;
- the lines of the Mesa source that name those chips are kept as evidence, because the
  point of the package is a driver that knows a chip the first package's driver does not;
- the probe is coh-vulkan-gpu-probe-v2.c, compiled with the chip list and the driver version;
- `--shim` builds a second Turnip (msm and kgsl back ends) with Mesa's drm-shim, for the
  checks that need no GPU. Nothing from that build goes into the package.
"""
import argparse
import hashlib
import json
import pathlib
import platform
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import base_build  # ../build.py, copied beside this file by the Dockerfile

SRC = pathlib.Path(__file__).resolve().parent
EVIDENCE_FILES = ('src/freedreno/common/freedreno_devices.py', 'src/freedreno/vulkan/tu_knl_kgsl.cc',
                  'src/freedreno/drm-shim/freedreno_noop.c')
EVIDENCE_PATTERN = re.compile(r'0x4405|FD8[0-9]{2}|[Aa]8[0-9]{2}\b|[Aa]8[Xx]{2}|[Gg][Ee][Nn]_?8|UBWC|FD_GPU_ID|chip_id|gpu_id\s*=')
EVIDENCE_LINES = 240
EVIDENCE_WIDTH = 200
NOTICE_LIMIT = 256 * 1024


def run(argv, cwd=None):
    print('+ ' + ' '.join(str(item) for item in argv), flush=True)
    subprocess.run([str(item) for item in argv], cwd=cwd, check=True)


def chip_ids(lock):
    values = [int(text, 16) for text in lock['kgsl_chip_ids']]
    if not values or len(set(values)) != len(values) or not all(0 < value <= 0xffffffff for value in values):
        raise ValueError('lock.json needs distinct 32-bit KGSL chip ids')
    return values


def driver_version(lock):
    """VK_MAKE_VERSION of the Mesa release, as Turnip reports it in driverVersion."""
    match = re.fullmatch(r'([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})', lock['mesa']['version'])
    if not match:
        raise ValueError('lock.json needs a released Mesa version, major.minor.patch')
    major, minor, patch = (int(part) for part in match.groups())
    return (major << 22) | (minor << 12) | patch


def probe_defines(lock):
    return ['-DCOH_ACCEPTED_CHIP_IDS=' + ','.join('0x%08xu' % value for value in chip_ids(lock)),
            '-DCOH_DRIVER_VERSION=%du' % driver_version(lock)]


def source_evidence(mesa):
    """The lines of the Mesa source that name the chips, with their line numbers."""
    found = {}
    for name in EVIDENCE_FILES:
        path = mesa / name
        if not path.is_file() or path.is_symlink():
            found[name] = {'present': False}
            continue
        data = path.read_bytes()
        lines = []
        for number, line in enumerate(data.decode('utf-8', 'replace').splitlines(), 1):
            if EVIDENCE_PATTERN.search(line):
                lines.append('%d: %s' % (number, line.strip()[:EVIDENCE_WIDTH]))
        found[name] = {'present': True, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                       'matching_lines': len(lines), 'lines': lines[:EVIDENCE_LINES]}
    version = mesa / 'VERSION'
    found['VERSION'] = version.read_text().strip()[:40] if version.is_file() else None
    return found


def notices(mesa, lock):
    """Mesa's own license texts, unmodified: docs/license.rst and everything under licenses/."""
    names = ['docs/license.rst'] + sorted(path.relative_to(mesa).as_posix()
                                         for path in (mesa / 'licenses').rglob('*') if path.is_file())
    parts = [('# Mesa Turnip %s\n\nSource: %s\n\n' % (lock['mesa']['version'], lock['mesa']['url'])).encode()]
    total = 0
    for name in names:
        path = mesa / name
        if not path.is_file() or path.is_symlink() or not 0 < path.stat().st_size <= 96 * 1024:
            raise ValueError('Missing or unsafe Mesa license text: ' + name)
        data = path.read_bytes()
        data.decode('utf-8')
        total += len(data)
        if total > NOTICE_LIMIT:
            raise ValueError('Excessive Mesa license text')
        parts.extend([('## Upstream ' + name + '\n\n').encode(), data, b'\n\n'])
    if len(names) < 2:
        raise ValueError('Mesa license catalog is missing')
    return b''.join(parts), names


def prepare(lock, work):
    """Sources downloaded against their pins and unpacked; glslang built and installed."""
    sources = {}
    for name in ('glslang', 'mesa'):
        pin = lock[name]
        if not re.fullmatch('[0-9a-f]{64}', str(pin.get('sha256'))):
            raise ValueError('lock.json has no checksum for ' + name + '; run the workflow in discover mode first')
        path = work / (name + ('.tar.gz' if name == 'glslang' else '.tar.xz'))
        wanted = {key: pin[key] for key in ('url', 'sha256', 'bytes') if pin.get(key) is not None}
        sources[name] = base_build.download(wanted, path)
        base_build.unpack(path, work, name + '-' + pin['version'])
    glslang = work / ('glslang-' + lock['glslang']['version'])
    run(['cmake', '-S', glslang, '-B', work / 'glslang-build', '-G', 'Ninja',
         '-DCMAKE_BUILD_TYPE=Release', '-DENABLE_OPT=OFF', '-DBUILD_TESTING=OFF', '-DGLSLANG_TESTS=OFF'])
    run(['cmake', '--build', work / 'glslang-build', '--parallel', '2'])
    run(['cmake', '--install', work / 'glslang-build'])
    return sources


def compile_probe(lock, output, fixture=False):
    source = SRC / lock['probe_source']
    command = ['cc', *lock['probe_compile_args'], *probe_defines(lock)]
    if fixture:
        command.append('-DCOH_VULKAN_GPU_PROBE_HOST_FIXTURE')
    run([*command, source, '-o', output, '-lvulkan'])
    return command


def tool_versions():
    return dict(meson=subprocess.check_output(['meson', '--version'], text=True).strip(),
                cmake=subprocess.check_output(['cmake', '--version'], text=True).splitlines()[0])


def build_package(lock, work, output):
    sources = prepare(lock, work)
    mesa = work / ('mesa-' + lock['mesa']['version'])
    evidence = source_evidence(mesa)
    print('MESA_SOURCE_EVIDENCE ' + json.dumps(evidence, sort_keys=True), flush=True)
    run(['meson', 'setup', work / 'mesa-build', mesa, *lock['mesa_options']])
    run(['ninja', '-C', work / 'mesa-build', '-j2'])
    output.mkdir()
    driver = output / 'libvulkan_freedreno.so'
    driver.write_bytes((work / 'mesa-build/src/freedreno/vulkan/libvulkan_freedreno.so').read_bytes())
    probe = output / 'coh-vulkan-gpu-probe'
    probe_command = compile_probe(lock, probe)
    run(['strip', driver, probe])
    text, names = notices(mesa, lock)
    (output / 'THIRD_PARTY_NOTICES.md').write_bytes(text)
    receipt = dict(format=2, architecture='aarch64', platform='linux', package=lock['package'],
        debian_image=lock['debian_image'], source_archives=sources, mesa_options=lock['mesa_options'],
        probe_source=lock['probe_source'],
        probe_source_sha256=hashlib.sha256((SRC / lock['probe_source']).read_bytes()).hexdigest(),
        probe_command=[str(item) for item in probe_command],
        kgsl_chip_ids=chip_ids(lock), driver_version=driver_version(lock),
        mesa_source_evidence=evidence, mesa_license_files=names,
        compiler=subprocess.check_output(['cc', '--version'], text=True).splitlines()[0],
        dpkg_packages=subprocess.check_output(
            ['dpkg-query', '-W', '-f=${Package}:${Architecture}=${Version}\n'], text=True).splitlines(),
        build_tools=tool_versions(),
        hardware_execution_validated=False, performance_validated=False)
    (output / 'container-build.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')


def build_shim(lock, work, output):
    """A Turnip that also has the msm back end, Mesa's no-op DRM shim, and a fixture probe."""
    mesa = work / ('mesa-' + lock['mesa']['version'])
    if not mesa.is_dir():
        prepare(lock, work)
    run(['meson', 'setup', work / 'mesa-shim-build', mesa, *lock['shim_mesa_options']])
    run(['ninja', '-C', work / 'mesa-shim-build', '-j2'])
    output.mkdir()
    built = work / 'mesa-shim-build'
    (output / 'libvulkan_freedreno.so').write_bytes((built / 'src/freedreno/vulkan/libvulkan_freedreno.so').read_bytes())
    shims = sorted(built.rglob('libfreedreno_noop_drm_shim.so'))
    if len(shims) != 1:
        raise ValueError('Expected one freedreno drm-shim library, found %d' % len(shims))
    (output / 'libfreedreno_noop_drm_shim.so').write_bytes(shims[0].read_bytes())
    compile_probe(lock, output / 'coh-vulkan-gpu-probe-fixture', fixture=True)
    (output / 'shim-build.json').write_text(json.dumps(dict(format=1, mesa=lock['mesa']['version'],
        shim_mesa_options=lock['shim_mesa_options'], build_tools=tool_versions(),
        for_checks_only=True, part_of_the_package=False), indent=2, sort_keys=True) + '\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=pathlib.Path, required=True)
    parser.add_argument('--shim', action='store_true')
    args = parser.parse_args()
    if platform.machine() != 'aarch64':
        raise ValueError('Actual ARM64/glibc build required')
    lock = json.loads((SRC / 'lock.json').read_text())
    work = pathlib.Path('/build')
    work.mkdir(exist_ok=True)
    (build_shim if args.shim else build_package)(lock, work, args.output)


if __name__ == '__main__':
    main()
