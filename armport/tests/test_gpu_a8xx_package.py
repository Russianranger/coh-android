"""The second driver package (Adreno 8xx): its recipe, its probe, and how the guest chooses it.

The app shipped one Turnip package, for the Thor's Adreno 740. The odin3 branch adds a second
one beside it for the AYN Odin 3's Adreno 830 (tools/android/gpu-runtime/a8xx). No test here
has a GPU. What they hold in place:

- the lock file names a released Mesa, the chips, and the donor's Windows probe by checksum;
- the packager refuses a package whose parts differ from their pins, and its manifest is one
  the guest accepts;
- the new native probe, compiled for real and run against a stand-in Vulkan and KGSL, reports
  the chip it saw in every outcome, refuses a chip that is not on its list before it touches
  Vulkan, and its output is what the guest's check expects;
- the guest reads the chip from KGSL, keeps the first package for the Thor's chips, takes the
  second only for a chip the first does not accept, and falls back to Software with the chip
  id in the reason for a chip neither names.
"""
import ctypes
import errno
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / 'tools/android/gpu-runtime/a8xx'
GUEST = ROOT / 'android/guest'
SESSION = '0123456789abcdef0123456789abcdef'
A830 = 0x44050001
VERSION = (26 << 22) | (3 << 12) | 3


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HAVE_RECIPE = (RECIPE / 'package.py').is_file()
HAVE_GUEST = (GUEST / 'client_gpu_profile.py').is_file() and (GUEST / 'diagnostic.py').is_file()
if HAVE_RECIPE:
    package = load('coh_a8xx_package', RECIPE / 'package.py')
if HAVE_GUEST:
    sys.path.insert(0, str(GUEST))
    import client_gpu_profile as gpu
    import diagnostic as base


def probe_result(**changes):
    value = {'format': 2, 'pointer_bits': 64, 'status': 'passed', 'failure_stage': '', 'vendor_id': 0x5143,
             'device_id': A830, 'device_type': 1, 'api_version': (1 << 22) | (3 << 12) | 290,
             'driver_version': VERSION, 'driver_id': 18, 'expected_driver_version': VERSION,
             'physical_device_count': 1, 'device_name': 'Turnip Adreno (TM) 830', 'driver_name': 'turnip Mesa driver',
             'driver_info': 'Mesa 26.3.3', 'kgsl_opened': True, 'kgsl_read': True, 'kgsl_errno': 0,
             'kgsl_chip_id': A830, 'kgsl_device_id': 1, 'kgsl_gpu_id': 0, 'kgsl_mmu_enabled': 1,
             'kgsl_gmem_bytes': 3 * 1024 * 1024, 'chip_accepted': True, 'kgsl_verified': True,
             'native_gpu_executed': True, 'fill_verified': True, 'bytes_verified': 4096, 'expected_bytes': 4096,
             'elapsed_ms': 12}
    value.update(changes)
    return value


def manifest(**changes):
    names = ('libvulkan_freedreno.so', 'coh-vulkan-gpu-probe', 'coh-gpu-probe.exe',
             'hardware-renderer-build-input.json', 'THIRD_PARTY_NOTICES.md')
    value = {'format': 2, 'role': 'client_hardware_renderer', 'package': 'adreno8xx', 'gpu_family': 'Adreno8xx',
             'kgsl_chip_ids': [0x44050000, A830], 'experimental': True, 'repository_commit': 'a' * 40,
             'run_url': 'https://github.com/Russianranger/coh-android/actions/runs/123',
             'mesa_version': '26.3.3', 'mesa_source_sha256': 'b' * 64, 'driver_version': VERSION,
             'platform': 'linux-arm64-gnu-bookworm', 'driver': 'turnip_kgsl', 'probe_protocol': 'COH_VULKAN_GPU_PROBE_V2',
             'files': {name: {'bytes': 9, 'sha256': 'c' * 64, 'mode': 0o755 if name == 'coh-vulkan-gpu-probe' else 0o644}
                       for name in names},
             'software_default': True, 'physical_hardware_validated': False}
    value.update(changes)
    return value


def marker(value):
    return 'COH_VULKAN_GPU_PROBE_V2 ' + json.dumps(value) + '\n'


def kgsl(chip=A830, **changes):
    value = {'format': 1, 'device': '/dev/kgsl-3d0', 'read': True, 'chip_id': chip, 'chip_id_hex': '0x%08x' % chip,
             'device_id': 1, 'gpu_id': 0, 'mmu_enabled': 1, 'gmem_bytes': 3 * 1024 * 1024,
             'first_package_accepts': chip in (0x43050a01, 0x43050b00) or chip & 0xffffff00 == 0x07040000}
    value.update(changes)
    return value


@unittest.skipUnless(HAVE_RECIPE, 'the recipe is not in this partial checkout')
class TheLockFile(unittest.TestCase):
    def setUp(self):
        self.lock = package.load_lock()

    def test_it_names_a_released_mesa_the_chips_and_the_donors_windows_probe(self):
        self.assertEqual(self.lock['archive'], 'hardware-renderer-a8xx.zip')
        self.assertEqual(package.chip_ids(self.lock), [0x44050000, 0x44050001])
        major, minor, patch = (int(part) for part in self.lock['mesa']['version'].split('.'))
        self.assertGreaterEqual((major, minor), (26, 2))   # the first line whose Turnip knows the 830 over KGSL
        self.assertEqual(package.driver_version(self.lock), (major << 22) | (minor << 12) | patch)
        self.assertEqual(self.lock['mesa']['url'], 'https://archive.mesa3d.org/mesa-%s.tar.xz' % self.lock['mesa']['version'])
        self.assertEqual(self.lock['pe32_probe']['sha256'], '42260989b06114d4dabc2c046c2c271a7459fcbd2cd62d4bcf8ca8fa6d39942a')
        self.assertEqual(self.lock['pe32_probe']['from_apk']['release_asset_id'], 635975286)
        self.assertEqual(self.lock['pe32_probe']['from_apk']['sha256'], '14d88da1796d155dc1b98e45ac642c7702ff3286e7ef0f2a0772f8e48693b12f')
        # The same image and the same options as the first package, but for the Mesa version.
        first = json.loads((RECIPE.parent / 'lock.json').read_text())
        self.assertEqual(self.lock['debian_image'], first['debian_image'])
        self.assertEqual(self.lock['mesa_options'], first['mesa_options'])
        self.assertEqual(self.lock['glslang'], first['glslang'])
        self.assertNotEqual(self.lock['mesa']['version'], first['mesa']['version'])

    def test_no_chip_of_the_first_package_is_in_it(self):
        for chip in package.chip_ids(self.lock):
            self.assertFalse(chip in (0x43050a01, 0x43050b00) or chip & 0xffffff00 == 0x07040000)

    def test_a_malformed_lock_is_refused(self):
        text = (RECIPE / 'lock.json').read_text()
        cases = {
            'format': lambda lock: lock.update(format=1),
            'archive': lambda lock: lock.update(archive='hardware-renderer.zip'),
            'not experimental': lambda lock: lock.update(experimental=False),
            'another site': lambda lock: lock['mesa'].update(url='https://example.org/mesa-26.3.3.tar.xz'),
            'a development version': lambda lock: lock['mesa'].update(version='27.0.0-devel'),
            'a short checksum': lambda lock: lock['mesa'].update(sha256='abc'),
            'no chip': lambda lock: lock.update(kgsl_chip_ids=[]),
            'a chip twice': lambda lock: lock.update(kgsl_chip_ids=['0x44050001', '0x44050001']),
            'a chip as a number': lambda lock: lock.update(kgsl_chip_ids=[1141178369]),
            'no probe pin': lambda lock: lock['pe32_probe'].update(sha256=None),
            'the msm back end': lambda lock: lock.update(mesa_options=[o.replace('kmds=kgsl', 'kmds=msm') for o in lock['mesa_options']]),
        }
        for name, change in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                lock = json.loads(text)
                change(lock)
                path = Path(folder) / 'lock.json'
                path.write_text(json.dumps(lock))
                with self.assertRaises((package.PackageError, KeyError, ValueError, TypeError)):
                    package.load_lock(path)

    def test_the_container_recipe_copies_what_the_build_reads_and_keeps_two_compiler_processes(self):
        dockerfile = (RECIPE / 'Dockerfile').read_text()
        self.assertIn('FROM ' + self.lock['debian_image'] + ' AS package', dockerfile)
        self.assertIn('meson==' + self.lock['meson'], dockerfile)
        self.assertIn('cmake==' + self.lock['cmake'], dockerfile)
        for name in ('lock.json', 'build.py', self.lock['probe_source']):
            self.assertIn('tools/android/gpu-runtime/a8xx/' + name, dockerfile)
        self.assertNotIn('gpu-runtime/build.py', dockerfile.replace('gpu-runtime/a8xx/build.py', ''))   # the first recipe is not used
        build = (RECIPE / 'build.py').read_text()
        self.assertEqual(build.count("'-j2'"), 2)
        self.assertEqual(build.count("'--parallel', '2'"), 1)
        self.assertNotIn('-j4', build)

    def test_the_mesa_pin_is_the_archive_the_discover_run_read(self):
        # Run 51906855641 (2026-12-26): what https://archive.mesa3d.org/mesa-26.3.3.tar.xz served.
        self.assertEqual(self.lock['mesa']['version'], '26.3.3')
        self.assertEqual(self.lock['mesa']['bytes'], 91813132)
        self.assertEqual(self.lock['mesa']['sha256'], '36d5dd6f96244ceb3ab27e93cd20da63c8c57800151d032955d4d7adc81df025')
        self.assertTrue(package.pinned(self.lock))

    def test_the_build_gives_the_probe_the_locks_chips_and_version(self):
        build = load('coh_a8xx_build', RECIPE / 'build.py')
        self.assertEqual(build.chip_ids(self.lock), package.chip_ids(self.lock))
        self.assertEqual(build.driver_version(self.lock), package.driver_version(self.lock))
        self.assertEqual(build.probe_defines(self.lock), [
            '-DCOH_ACCEPTED_CHIP_IDS=0x44050000u,0x44050001u', '-DCOH_DRIVER_VERSION=%du' % package.driver_version(self.lock)])
        # The no-GPU checks use the same options plus the msm back end and Mesa's DRM shim; the lock holds none of that.
        self.assertEqual([option for option in build.shim_options(self.lock) if option not in self.lock['mesa_options']],
                         ['-Dfreedreno-kmds=msm,kgsl', '-Dtools=drm-shim', '-Dxlib-lease=disabled'])
        self.assertNotIn('shim_mesa_options', self.lock)
        with self.assertRaises(ValueError):
            build.shim_options(dict(self.lock, mesa_options=['-Dfreedreno-kmds=msm']))
        with tempfile.TemporaryDirectory() as folder:
            mesa = Path(folder)
            (mesa / 'src/freedreno/common').mkdir(parents=True)
            (mesa / 'src/freedreno/common/freedreno_devices.py').write_text(
                'x = 1\n    GPUId(chip_id=0x44050001, name="FD830"),\nunrelated\n# A8XX gen8\n')
            (mesa / 'VERSION').write_text('26.3.3\n')
            evidence = build.source_evidence(mesa)
        devices = evidence['src/freedreno/common/freedreno_devices.py']
        self.assertEqual(devices['lines'], ['2: GPUId(chip_id=0x44050001, name="FD830"),', '4: # A8XX gen8'])
        self.assertEqual(evidence['VERSION'], '26.3.3')
        self.assertEqual(evidence['src/freedreno/vulkan/tu_knl_kgsl.cc'], {'present': False})


@unittest.skipUnless(HAVE_RECIPE, 'the recipe is not in this partial checkout')
class TheSourceArchives(unittest.TestCase):
    """build.py's download and unpack: what the container does with the two pinned archives."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.build = load('coh_a8xx_build_archives', RECIPE / 'build.py')

    def archive(self, entries):
        path = self.folder / ('source-%d.tar.gz' % len(list(self.folder.iterdir())))
        with tarfile.open(path, 'w:gz') as archive:
            for entry in entries:
                info = tarfile.TarInfo(entry['name'])
                kind = entry.get('kind', 'file')
                data = entry.get('data', b'')
                info.mode = entry.get('mode', 0o644)
                if kind == 'dir':
                    info.type = tarfile.DIRTYPE
                elif kind == 'link':
                    info.type, info.linkname = tarfile.SYMTYPE, entry['target']
                elif kind == 'hard':
                    info.type, info.linkname = tarfile.LNKTYPE, entry['target']
                elif kind == 'device':
                    info.type = tarfile.CHRTYPE
                else:
                    info.size = len(data)
                archive.addfile(info, io.BytesIO(data) if kind == 'file' else None)
        return path

    def test_an_ordinary_source_tree_is_extracted_with_its_links_and_modes(self):
        path = self.archive([{'name': 'mesa-1', 'kind': 'dir'}, {'name': 'mesa-1/VERSION', 'data': b'1\n'},
                             {'name': 'mesa-1/bin/tool.py', 'data': b'#!/usr/bin/env python3\n', 'mode': 0o755},
                             {'name': 'mesa-1/bin/alias', 'kind': 'link', 'target': 'tool.py'},
                             {'name': 'mesa-1/src/deep/file.c', 'data': b'int x;\n'}])
        out = self.folder / 'out'
        out.mkdir()
        self.assertEqual(self.build.unpack(path, out, 'mesa-1'), {'members': 5, 'bytes': 32})
        self.assertEqual((out / 'mesa-1/VERSION').read_bytes(), b'1\n')
        self.assertEqual(stat.S_IMODE((out / 'mesa-1/bin/tool.py').stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((out / 'mesa-1/src/deep/file.c').stat().st_mode), 0o644)
        self.assertEqual(os.readlink(out / 'mesa-1/bin/alias'), 'tool.py')
        with self.assertRaises(ValueError):          # never over an existing tree
            self.build.unpack(path, out, 'mesa-1')

    def test_a_member_that_could_leave_the_tree_or_is_not_a_plain_file_stops_everything(self):
        good = {'name': 'mesa-1/ok', 'data': b'ok'}
        cases = {
            'another top folder': [{'name': 'other/x', 'data': b'x'}],
            'a parent step': [{'name': 'mesa-1/../escape', 'data': b'x'}],
            'an absolute path': [{'name': '/etc/passwd', 'data': b'x'}],
            'a dot step': [{'name': 'mesa-1/./x', 'data': b'x'}],
            'a backslash': [{'name': 'mesa-1/a\\b', 'data': b'x'}],
            'the same name twice': [{'name': 'mesa-1/x', 'data': b'1'}, {'name': 'mesa-1/x', 'data': b'2'}],
            'a hard link': [{'name': 'mesa-1/h', 'kind': 'hard', 'target': 'mesa-1/ok'}],
            'a device': [{'name': 'mesa-1/dev', 'kind': 'device'}],
            'a link out of the tree': [{'name': 'mesa-1/l', 'kind': 'link', 'target': '../../etc/passwd'}],
            'an absolute link': [{'name': 'mesa-1/l', 'kind': 'link', 'target': '/etc/passwd'}],
            'a link to nothing in the archive': [{'name': 'mesa-1/l', 'kind': 'link', 'target': 'missing'}],
            'a file under a link': [{'name': 'mesa-1/l', 'kind': 'link', 'target': 'ok'}, {'name': 'mesa-1/l/x', 'data': b'x'}],
            'a file under a file': [{'name': 'mesa-1/ok/x', 'data': b'x'}],
        }
        for index, (name, entries) in enumerate(cases.items()):
            with self.subTest(name):
                out = self.folder / ('out-%d' % index)
                out.mkdir()
                with self.assertRaises(ValueError):
                    self.build.unpack(self.archive([good] + entries), out, 'mesa-1')
                self.assertFalse(any(path.is_file() for path in out.rglob('*')), 'something was written before the refusal')
        self.assertFalse((self.folder / 'escape').exists())

    def test_the_bounds_on_count_and_size_hold(self):
        out = self.folder / 'out'
        out.mkdir()
        with self.assertRaises(ValueError):
            self.build.unpack(self.archive([]), out, 'mesa-1')
        with mock.patch.object(self.build, 'UNPACK_MEMBERS', 2), self.assertRaisesRegex(ValueError, '3 members'):
            self.build.unpack(self.archive([{'name': 'mesa-1/%d' % i, 'data': b'x'} for i in range(3)]), out, 'mesa-1')
        with mock.patch.object(self.build, 'UNPACK_BYTES', 5), self.assertRaisesRegex(ValueError, '6 bytes'):
            self.build.unpack(self.archive([{'name': 'mesa-1/a', 'data': b'123456'}]), out, 'mesa-1')
        with mock.patch.object(self.build, 'UNPACK_MEMBER_BYTES', 5), self.assertRaises(ValueError):
            self.build.unpack(self.archive([{'name': 'mesa-1/a', 'data': b'123456'}]), out, 'mesa-1')
        # The pinned Mesa archive is inside the download bound; the first recipe's 96 MB would be close.
        self.assertGreater(self.build.DOWNLOAD_LIMIT, 2 * package.load_lock()['mesa']['bytes'] - 1)

    def test_a_download_is_kept_only_when_it_is_the_pinned_archive(self):
        served = b'the archive' * 100

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *arguments):
                return False
        pin = {'url': 'https://archive.mesa3d.org/mesa-1.tar.xz', 'sha256': hashlib.sha256(served).hexdigest(), 'bytes': len(served)}
        with mock.patch.object(self.build.urllib.request, 'urlopen', side_effect=lambda request, timeout: Response(served)) as opened:
            self.assertEqual(self.build.download(pin, self.folder / 'a'), {'bytes': len(served), 'sha256': pin['sha256'], 'url': pin['url']})
            self.assertEqual(opened.call_args.args[0].full_url, pin['url'])
            self.assertEqual(self.build.download({key: pin[key] for key in ('url', 'sha256')}, self.folder / 'b')['bytes'], len(served))
            for change in ({'sha256': 'e' * 64}, {'bytes': len(served) + 1}):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'Pinned source archive differs'):
                    self.build.download(dict(pin, **change), self.folder / 'c')
            with mock.patch.object(self.build, 'DOWNLOAD_LIMIT', 10), self.assertRaisesRegex(ValueError, 'Oversized'):
                self.build.download(pin, self.folder / 'd')

    def test_a_build_without_a_checksum_in_the_lock_does_not_start(self):
        for name in ('mesa', 'glslang'):
            lock = package.load_lock()
            lock[name]['sha256'] = None
            with self.subTest(name), mock.patch.object(self.build, 'download', side_effect=AssertionError('fetched without a pin')):
                with self.assertRaisesRegex(ValueError, 'no checksum for ' + name):
                    self.build.prepare(lock, self.folder)


@unittest.skipUnless(HAVE_RECIPE, 'the recipe is not in this partial checkout')
class ThePackager(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.lock = package.load_lock()
        self.lock['mesa'].update(bytes=45000000, sha256='d' * 64)

    def test_a_chip_is_found_in_each_form_mesas_table_may_write_it(self):
        chip = 0x44050001
        forms = {'exact': chip, 'any_patch': 0x440500ff, 'any_fuse': 0xffff44050001, 'any_fuse_any_patch': 0xffff440500ff}
        for name, value in forms.items():
            with self.subTest(name):
                driver = b'\x7fELF' + b'\x00' * 13 + value.to_bytes(8, 'little') + b'tail'
                found = package.chip_table_evidence(driver, [chip])['0x44050001']
                self.assertEqual(found[name], 1)
                self.assertEqual(sum(found.values()), 1)
        self.assertEqual(package.chip_table_evidence(b'nothing here', [chip]),
                         {'0x44050001': {'exact': 0, 'any_patch': 0, 'any_fuse': 0, 'any_fuse_any_patch': 0}})
        # The 32-bit value alone, with something else in the upper half, is not a table entry.
        self.assertEqual(sum(package.chip_table_evidence(chip.to_bytes(4, 'little') + b'\x01\x00\x00\x00', [chip])['0x44050001'].values()), 0)

    def donor(self, probe=b'MZ probe', inner_extra=b''):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, 'w') as archive:
            archive.writestr('coh-gpu-probe.exe', probe)
            archive.writestr('libvulkan_freedreno.so', b'first driver' + inner_extra)
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, 'w') as archive:
            archive.writestr('assets/runtime/hardware-renderer.zip', inner.getvalue())
            archive.writestr('classes.dex', b'dex')
        path = self.folder / 'donor.apk'
        path.write_bytes(outer.getvalue())
        return path, inner.getvalue(), probe

    def test_the_windows_probe_is_taken_from_the_donor_only_when_all_three_pins_hold(self):
        path, inner, probe = self.donor()
        lock = json.loads(json.dumps(self.lock))
        lock['pe32_probe'].update(package.pin(probe))
        lock['pe32_probe']['from_archive'].update(package.pin(inner))
        lock['pe32_probe']['from_apk'].update(package.pin(path.read_bytes()))
        self.assertEqual(package.donor_probe(path, lock), probe)
        for place in ('from_apk', 'from_archive', None):
            with self.subTest(place):
                changed = json.loads(json.dumps(lock))
                (changed['pe32_probe'][place] if place else changed['pe32_probe'])['sha256'] = 'e' * 64
                with self.assertRaises(package.PackageError):
                    package.donor_probe(path, changed)

    def container(self, lock):
        out = self.folder / 'container'
        out.mkdir()
        (out / 'libvulkan_freedreno.so').write_bytes(b'driver ' + (0x44050001).to_bytes(8, 'little'))
        (out / 'coh-vulkan-gpu-probe').write_bytes(b'probe COH_VULKAN_GPU_PROBE_V2 x')
        (out / 'THIRD_PARTY_NOTICES.md').write_bytes(b'# Mesa\n')
        receipt = {'format': 2, 'architecture': 'aarch64', 'platform': 'linux', 'package': lock['package'],
                   'debian_image': lock['debian_image'], 'mesa_options': lock['mesa_options'],
                   'probe_source': lock['probe_source'],
                   'probe_source_sha256': package.file_pin(RECIPE / lock['probe_source'])['sha256'],
                   'kgsl_chip_ids': package.chip_ids(lock), 'driver_version': package.driver_version(lock),
                   'source_archives': {name: {'url': lock[name]['url'], 'sha256': lock[name]['sha256'],
                                              'bytes': lock[name].get('bytes') or 7} for name in ('mesa', 'glslang')},
                   'mesa_source_evidence': {'VERSION': lock['mesa']['version'],
                                            'src/freedreno/common/freedreno_devices.py': {'present': True, 'lines': ['1: x']}},
                   'compiler': 'cc (Debian 12.2.0-14) 12.2.0', 'dpkg_packages': ['libc6:arm64=2.36'],
                   'build_tools': {'meson': lock['meson'], 'cmake': 'cmake version ' + lock['cmake']},
                   'hardware_execution_validated': False, 'performance_validated': False}
        (out / 'container-build.json').write_text(json.dumps(receipt))
        return out, receipt

    def checks(self, directory, lock):
        """binary_checks without readelf: the real one needs real ARM64 files and runs in CI."""
        driver = (Path(directory) / 'libvulkan_freedreno.so').read_bytes()
        return {'chip_table': package.chip_table_evidence(driver, package.chip_ids(lock)), 'stand_in': True}

    def test_a_package_is_written_checked_again_and_accepted_by_the_guest(self):
        probe = b'MZ windows probe'
        self.lock['pe32_probe'].update(package.pin(probe))
        out, _ = self.container(self.lock)
        commit, run = 'a' * 40, 'https://github.com/Russianranger/coh-android/actions/runs/77'
        with mock.patch.object(package, 'binary_checks', side_effect=self.checks):
            outer = package.package(out, self.folder / 'package', self.lock, commit, run, probe)
            archive = self.folder / 'package' / 'hardware-renderer-a8xx.zip'
            self.assertEqual(outer['files'], {'hardware-renderer-a8xx.zip': package.file_pin(archive)})
            with zipfile.ZipFile(archive) as stored:
                self.assertEqual(sorted(stored.namelist()), sorted([
                    'THIRD_PARTY_NOTICES.md', 'coh-gpu-probe.exe', 'coh-vulkan-gpu-probe',
                    'hardware-renderer-build-input.json', 'hardware-renderer-manifest.json', 'libvulkan_freedreno.so']))
                modes = {entry.filename: stat.S_IMODE(entry.external_attr >> 16) for entry in stored.infolist()}
                inner = json.loads(stored.read('hardware-renderer-manifest.json'))
                self.assertEqual(stored.read('coh-gpu-probe.exe'), probe)
            self.assertEqual(modes['coh-vulkan-gpu-probe'], 0o755)
            self.assertEqual({mode for name, mode in modes.items() if name != 'coh-vulkan-gpu-probe'}, {0o644})
            self.assertIs(inner['experimental'], True)
            self.assertIs(inner['physical_hardware_validated'], False)
            self.assertEqual(inner['kgsl_chip_ids'], [0x44050000, 0x44050001])
            if HAVE_GUEST:
                gpu.validate_manifest_a8xx(inner)
                self.assertEqual(set(inner['files']) | {'hardware-renderer-manifest.json'}, gpu.MEMBERS)
            # Built twice from the same parts, the archive is the same bytes.
            first = archive.read_bytes()
            shutil.rmtree(self.folder / 'package')
            package.package(out, self.folder / 'package', self.lock, commit, run, probe)
            self.assertEqual(archive.read_bytes(), first)
            # Any later change to the archive or to the commit it names is found.
            package.verify(self.folder / 'package', self.lock, commit)
            with self.assertRaises(package.PackageError):
                package.verify(self.folder / 'package', self.lock, 'b' * 40)
            (self.folder / 'package' / 'extra.txt').write_text('x')
            with self.assertRaises(package.PackageError):
                package.verify(self.folder / 'package', self.lock, commit)

    def test_a_package_is_refused_when_a_part_differs_from_what_the_lock_says(self):
        probe = b'MZ windows probe'
        self.lock['pe32_probe'].update(package.pin(probe))
        commit, run = 'a' * 40, 'https://github.com/Russianranger/coh-android/actions/runs/77'
        cases = {
            'another windows probe': dict(probe=b'MZ other'),
            'no commit': dict(commit='abc'),
            'no run': dict(run='https://example.org/run/1'),
            'another mesa archive': dict(receipt=lambda r: r['source_archives']['mesa'].update(sha256='f' * 64)),
            'another mesa version in the source': dict(receipt=lambda r: r['mesa_source_evidence'].update(VERSION='26.0.0')),
            'other build options': dict(receipt=lambda r: r.update(mesa_options=['-Dfreedreno-kmds=msm'])),
            'another probe source': dict(receipt=lambda r: r.update(probe_source_sha256='0' * 64)),
            'other chips': dict(receipt=lambda r: r.update(kgsl_chip_ids=[0x43050a01])),
            'claims hardware': dict(receipt=lambda r: r.update(hardware_execution_validated=True)),
            'another compiler': dict(receipt=lambda r: r.update(compiler='clang 17')),
            'no device table': dict(receipt=lambda r: r['mesa_source_evidence'].pop('src/freedreno/common/freedreno_devices.py')),
            'a driver without the chips': dict(driver=b'driver with no table'),
        }
        for name, case in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.folder / 'container', ignore_errors=True)
                shutil.rmtree(self.folder / 'package', ignore_errors=True)
                out, receipt = self.container(self.lock)
                if 'receipt' in case:
                    case['receipt'](receipt)
                    (out / 'container-build.json').write_text(json.dumps(receipt))
                if 'driver' in case:
                    (out / 'libvulkan_freedreno.so').write_bytes(case['driver'])

                def checks(directory, lock):
                    found = self.checks(directory, lock)
                    package.require(all(any(counts.values()) for counts in found['chip_table'].values()), 'no table entry')
                    return found
                with mock.patch.object(package, 'binary_checks', side_effect=checks), self.assertRaises(package.PackageError):
                    package.package(out, self.folder / 'package', self.lock, case.get('commit', commit),
                                    case.get('run', run), case.get('probe', probe))
        unpinned = json.loads(json.dumps(self.lock))
        unpinned['mesa'].update(sha256=None, bytes=None)
        shutil.rmtree(self.folder / 'container', ignore_errors=True)
        out, _ = self.container(self.lock)
        with self.assertRaises(package.PackageError):
            package.package(out, self.folder / 'package', unpinned, commit, run, probe)

    def test_discovery_reads_what_the_site_serves_and_says_whether_the_lock_agrees(self):
        served = b'a mesa tarball'
        answers = {self.lock['mesa']['url']: served,
                   self.lock['mesa']['url'] + '.sha256sum': (hashlib.sha256(served).hexdigest() + '  mesa.tar.xz\n').encode()}
        with mock.patch.object(package, 'fetch', side_effect=lambda url, limit=0: answers[url]):
            result = package.discover(self.lock)
            self.assertEqual(result['served'], package.pin(served))
            self.assertIs(result['served_matches_published'], True)
            self.assertIs(result['lock_matches_served'], False)
            self.lock['mesa'].update(package.pin(served))
            self.assertIs(package.discover(self.lock)['lock_matches_served'], True)
        with mock.patch.object(package, 'fetch', side_effect=lambda url, limit=0: served if url.endswith('.xz') else b'garbage'):
            self.assertIs(package.discover(self.lock)['served_matches_published'], False)


@unittest.skipUnless(HAVE_RECIPE and HAVE_GUEST and shutil.which('cc'), 'needs the recipe, the guest module and a C compiler')
class TheProbeRunForReal(unittest.TestCase):
    """coh-vulkan-gpu-probe-v2.c, compiled as the package compiles it, against a stand-in Vulkan and KGSL."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.binary = Path(cls.temporary.name) / 'probe'
        lock = package.load_lock()
        build = load('coh_a8xx_build_for_probe', RECIPE / 'build.py')
        cls.version = package.driver_version(lock)
        command = ['cc', *lock['probe_compile_args'], '-U_FORTIFY_SOURCE', '-I', str(RECIPE / 'test'),
                   *build.probe_defines(lock), str(RECIPE / lock['probe_source']), str(RECIPE / 'test/fake_vulkan.c'),
                   '-Wl,--wrap=open', '-Wl,--wrap=ioctl', '-o', str(cls.binary)]
        done = subprocess.run(command, capture_output=True, text=True)
        if done.returncode:
            raise AssertionError('the probe does not compile:\n' + done.stderr[-3000:])
        cls.manifest = manifest(driver_version=cls.version, mesa_version=lock['mesa']['version'])

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def run_probe(self, arguments=(), **environment):
        settings = {'VK_DRIVER_FILES': '/private/icd.json', 'VK_ICD_FILENAMES': '/private/icd.json',
                    'FAKE_VK_VERSION': str(self.version)}
        settings.update({key: str(value) for key, value in environment.items() if value is not None})
        for key, value in environment.items():
            if value is None:
                settings.pop(key, None)
        done = subprocess.run([str(self.binary), *arguments], env=settings, capture_output=True, text=True, timeout=30)
        lines = [line for line in done.stdout.splitlines() if line.startswith('COH_VULKAN_GPU_PROBE_V2 ')]
        self.assertEqual(len(lines), 1, done.stdout + done.stderr)
        self.assertIn('COH_VULKAN_GPU_PROBE_BUILD:production', done.stderr)
        return done.returncode, json.loads(lines[0][len('COH_VULKAN_GPU_PROBE_V2 '):]), done.stdout

    def test_on_an_accepted_chip_it_passes_and_the_guest_accepts_its_report(self):
        for chip in (0x44050000, 0x44050001):
            with self.subTest(chip=hex(chip)):
                code, value, text = self.run_probe(FAKE_KGSL_CHIP=hex(chip))
                self.assertEqual(code, 0)
                self.assertEqual((value['status'], value['kgsl_chip_id'], value['device_id']), ('passed', chip, chip))
                self.assertEqual(value['device_name'], 'Turnip Adreno (TM) 830')
                accepted = gpu.validate_vulkan_probe_a8xx(text, self.manifest, kgsl(chip))
                self.assertEqual(accepted, value)
                self.assertEqual(set(value), set(probe_result()))

    def test_a_chip_that_is_not_on_its_list_is_named_and_vulkan_is_never_reached(self):
        # FAKE_VK_FAIL=instance would turn a Vulkan call into stage "instance": the stage stays "chip".
        for chip in (0x43050a01, 0x44050a31, 0x44030000):
            with self.subTest(chip=hex(chip)):
                code, value, text = self.run_probe(FAKE_KGSL_CHIP=hex(chip), FAKE_VK_FAIL='instance')
                self.assertEqual((code, value['status'], value['failure_stage']), (1, 'failed', 'chip'))
                self.assertEqual(value['kgsl_chip_id'], chip)
                self.assertIs(value['kgsl_read'], True)
                self.assertIs(value['chip_accepted'], False)
                self.assertEqual((value['vendor_id'], value['driver_version'], value['physical_device_count']), (0, 0, 0))
                with self.assertRaisesRegex(gpu.GPUProfileError, 'stopped at: chip \\(chip 0x%08x' % chip):
                    gpu.validate_vulkan_probe_a8xx(text, self.manifest, kgsl(chip))

    def test_a_kgsl_that_cannot_be_opened_or_does_not_answer_is_reported_with_its_error(self):
        cases = {'absent': dict(FAKE_KGSL='absent', expect=(False, False, errno.ENOENT)),
                 'denied': dict(FAKE_KGSL='denied', expect=(False, False, errno.EACCES)),
                 'no answer': dict(FAKE_KGSL_IOCTL='fail', expect=(True, False, errno.EINVAL))}
        for name, case in cases.items():
            with self.subTest(name):
                expect = case.pop('expect')
                code, value, _ = self.run_probe(**case)
                self.assertEqual((code, value['failure_stage']), (1, 'kgsl'))
                self.assertEqual((value['kgsl_opened'], value['kgsl_read'], value['kgsl_errno']), expect)
                self.assertEqual(value['kgsl_chip_id'], 0)

    def test_each_later_step_that_fails_is_the_stage_it_reports(self):
        cases = {'instance': dict(FAKE_VK_FAIL='instance'), 'devices': dict(FAKE_VK_DEVICES=2),
                 'identity': dict(FAKE_VK_VERSION=(26 << 22)), 'queues': dict(FAKE_VK_FAIL='queues'),
                 'device': dict(FAKE_VK_FAIL='device'), 'buffer': dict(FAKE_VK_FAIL='buffer'),
                 'memory': dict(FAKE_VK_FAIL='memory'), 'map': dict(FAKE_VK_FAIL='map'), 'pool': dict(FAKE_VK_FAIL='pool'),
                 'command': dict(FAKE_VK_FAIL='command'), 'fence': dict(FAKE_VK_FAIL='fence'),
                 'submit': dict(FAKE_VK_FAIL='submit'), 'wait': dict(FAKE_VK_FAIL='wait'),
                 'readback': dict(FAKE_VK_FILL='skip')}
        for stage, case in cases.items():
            with self.subTest(stage):
                code, value, text = self.run_probe(**case)
                self.assertEqual((code, value['status'], value['failure_stage']), (1, 'failed', stage))
                self.assertEqual(value['kgsl_chip_id'], A830)
                self.assertIs(value['fill_verified'], False)
                with self.assertRaisesRegex(gpu.GPUProfileError, 'stopped at: ' + stage):
                    gpu.validate_vulkan_probe_a8xx(text, self.manifest, kgsl())
        self.assertEqual(self.run_probe(FAKE_VK_DEVICES=2)[1]['physical_device_count'], 2)

    def test_what_is_not_this_packages_turnip_on_this_chip_stops_at_identity(self):
        cases = {'another driver': dict(FAKE_VK_DRIVER_ID=13), 'another vendor': dict(FAKE_VK_VENDOR=0x10de),
                 'another device than kgsl named': dict(FAKE_VK_DEVICE_ID=0x44050000),
                 'the first packages turnip': dict(FAKE_VK_VERSION=(26 << 22))}
        for name, case in cases.items():
            with self.subTest(name):
                code, value, _ = self.run_probe(**case)
                self.assertEqual((code, value['failure_stage']), (1, 'identity'))
                self.assertIs(value['native_gpu_executed'], False)

    def test_an_argument_or_a_forcing_environment_is_refused_before_anything_is_opened(self):
        code, value, _ = self.run_probe(arguments=('--anything',))
        self.assertEqual((code, value['failure_stage'], value['kgsl_opened']), (1, 'arguments', False))
        for case in (dict(VK_ICD_FILENAMES='/other/icd.json'), dict(VK_DRIVER_FILES=None), dict(VK_ICD_FILENAMES=None),
                     dict(VK_DRIVER_FILES='relative.json', VK_ICD_FILENAMES='relative.json'),
                     dict(VK_DRIVER_FILES='/a.json:/b.json', VK_ICD_FILENAMES='/a.json:/b.json'),
                     dict(TU_FORCE_GPU_ID='830'), dict(MESA_VK_DEVICE_SELECT='x'), dict(VK_INSTANCE_LAYERS='x'),
                     dict(VK_LAYER_PATH='/x'), dict(VK_ADD_DRIVER_FILES='/x'), dict(FD_GPU_ID='830')):
            with self.subTest(case=case):
                code, value, _ = self.run_probe(**case)
                self.assertEqual((code, value['failure_stage'], value['kgsl_opened']), (1, 'environment', False))

    def test_a_drivers_text_cannot_break_the_report_line(self):
        code, value, text = self.run_probe(FAKE_VK_NAME='Adreno "830"\\ \x07 ' + 'x' * 300)
        self.assertEqual(code, 0)
        self.assertEqual(value['device_name'][:16], 'Adreno ?830?? ? ')
        self.assertEqual(len(value['device_name']), 96)
        gpu.validate_vulkan_probe_a8xx(text, self.manifest, kgsl())


@unittest.skipUnless(HAVE_GUEST, 'the guest module is not in this partial checkout')
class TheChipAsTheKernelNamesIt(unittest.TestCase):
    def kernel(self, chip=A830, fail=None):
        calls = []

        def opener(path, flags):
            calls.append(('open', path, flags))
            return os.open(os.devnull, os.O_RDWR)

        def control(descriptor, request, argument, mutate):
            calls.append(('ioctl', request, bytes(argument), mutate))
            if fail:
                raise OSError(fail, os.strerror(fail))
            kind, address, size = struct.unpack('=IxxxxQQ', bytes(argument))
            assert (kind, size) == (1, 40)
            ctypes.memmove(address, struct.pack('=IIIxxxxQIxxxxQ', 7, chip, 1, 0x1000, 0, 3 * 1024 * 1024), 40)
            return 0
        return opener, control, calls

    def test_it_asks_kgsl_for_its_device_info_and_reads_the_chip(self):
        opener, control, calls = self.kernel()
        record = gpu.read_kgsl_device(opener=opener, control=control)
        self.assertEqual(record, {'format': 1, 'device': '/dev/kgsl-3d0', 'read': True, 'chip_id': A830,
                                  'chip_id_hex': '0x44050001', 'device_id': 7, 'gpu_id': 0, 'mmu_enabled': 1,
                                  'gmem_bytes': 3 * 1024 * 1024, 'first_package_accepts': False})
        self.assertEqual(calls[0], ('open', '/dev/kgsl-3d0', os.O_RDWR | os.O_CLOEXEC))
        self.assertEqual((calls[1][0], calls[1][1], calls[1][3]), ('ioctl', 0xC0180902, True))
        # _IOWR(0x09, 0x2, 24 bytes): read and write, the size, KGSL's type, request 2.
        self.assertEqual(gpu.KGSL_GETPROPERTY, (3 << 30) | (24 << 16) | (0x09 << 8) | 0x2)
        self.assertEqual(struct.calcsize(gpu.KGSL_DEVINFO), 40)
        self.assertIs(gpu.read_kgsl_device(opener=self.kernel(0x43050a01)[0], control=self.kernel(0x43050a01)[1])['first_package_accepts'], True)

    def test_a_device_without_kgsl_or_one_that_refuses_is_a_record_never_an_error(self):
        def missing(path, flags):
            raise OSError(errno.ENOENT, 'no such file')

        def denied(path, flags):
            raise OSError(errno.EACCES, 'denied')
        self.assertEqual(gpu.read_kgsl_device(opener=missing), {'format': 1, 'device': '/dev/kgsl-3d0', 'read': False, 'error': 'open_ENOENT'})
        self.assertEqual(gpu.read_kgsl_device(opener=denied)['error'], 'open_EACCES')
        opener, control, _ = self.kernel(fail=errno.EINVAL)
        self.assertEqual(gpu.read_kgsl_device(opener=opener, control=control), {
            'format': 1, 'device': '/dev/kgsl-3d0', 'read': False, 'error': 'ioctl_EINVAL'})
        # On this machine there is no such device: the real call says so and raises nothing.
        self.assertIs(gpu.read_kgsl_device(path='/dev/coh-no-such-kgsl')['read'], False)

    def test_the_first_package_keeps_exactly_the_chips_its_own_probe_accepts(self):
        for chip in (0x43050a01, 0x43050b00, 0x07040000, 0x070400ff):
            self.assertTrue(gpu.a740_chip(chip), hex(chip))
        for chip in (0x44050000, 0x44050001, 0x44050a31, 0x43050a00, 0x43051401, 0x07030001, 0x07040100, 0):
            self.assertFalse(gpu.a740_chip(chip), hex(chip))
        probe = ROOT / 'android/native/coh-vulkan-gpu-probe.c'
        if probe.is_file():   # not in every partial checkout
            source = probe.read_text()
            self.assertIn('id == UINT32_C(0x43050a01) || id == UINT32_C(0x43050b00) ||', source)
            self.assertIn('(id & UINT32_C(0xffffff00)) == UINT32_C(0x07040000)', source)

    def test_the_second_package_is_taken_only_for_a_chip_the_first_does_not_accept_and_only_when_it_is_installed(self):
        pinned = {gpu.ARCHIVE: 'a' * 64, gpu.A8XX_ARCHIVE: 'b' * 64}
        self.assertEqual(gpu.choose_package(kgsl(A830), pinned), ('hardware-renderer-a8xx.zip', True))
        self.assertEqual(gpu.choose_package(kgsl(0x44050a31), pinned), ('hardware-renderer-a8xx.zip', True))
        for chip in (0x43050a01, 0x43050b00, 0x07040003):
            self.assertEqual(gpu.choose_package(kgsl(chip), pinned), ('hardware-renderer.zip', False))
        self.assertEqual(gpu.choose_package(kgsl(A830), {gpu.ARCHIVE: 'a' * 64}), ('hardware-renderer.zip', False))
        self.assertEqual(gpu.choose_package(kgsl(A830), {gpu.A8XX_ARCHIVE: 'not a checksum'}), ('hardware-renderer.zip', False))
        self.assertEqual(gpu.choose_package({'read': False, 'error': 'open_ENOENT'}, pinned), ('hardware-renderer.zip', False))


@unittest.skipUnless(HAVE_GUEST, 'the guest module is not in this partial checkout')
class TheSecondPackagesChecks(unittest.TestCase):
    def test_its_manifest_is_accepted_and_each_difference_is_refused(self):
        gpu.validate_manifest_a8xx(manifest())
        cases = {
            'the first format': dict(format=1), 'another role': dict(role='x'), 'another package': dict(package='adreno740'),
            'not experimental': dict(experimental=False), 'claims hardware': dict(physical_hardware_validated=True),
            'software not the default': dict(software_default=False), 'another platform': dict(platform='linux-x86_64'),
            'another driver': dict(driver='turnip_msm'), 'the first probe': dict(probe_protocol='COH_VULKAN_GPU_PROBE_V1'),
            'a version that does not match its number': dict(driver_version=26 << 22),
            'a mesa before the 830': dict(mesa_version='26.1.2', driver_version=(26 << 22) | (1 << 12) | 2),
            'a development mesa': dict(mesa_version='27.0.0-devel'), 'no chips': dict(kgsl_chip_ids=[]),
            'a chip of the first package': dict(kgsl_chip_ids=[0x43050a01]), 'a chip twice': dict(kgsl_chip_ids=[A830, A830]),
            'a chip as text': dict(kgsl_chip_ids=['0x44050001']), 'no commit': dict(repository_commit='abc'),
            'no source checksum': dict(mesa_source_sha256='x'), 'another run': dict(run_url='https://example.org/1'),
        }
        for name, change in cases.items():
            with self.subTest(name), self.assertRaises(gpu.GPUProfileError):
                gpu.validate_manifest_a8xx(manifest(**change))
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_manifest_a8xx({key: value for key, value in manifest().items() if key != 'experimental'})
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_manifest_a8xx(dict(manifest(), extra=1))
        for change in (lambda files: files.pop('coh-gpu-probe.exe'), lambda files: files.update(extra={'bytes': 1, 'sha256': 'c' * 64, 'mode': 0o644}),
                       lambda files: files['coh-vulkan-gpu-probe'].update(mode=0o644), lambda files: files['libvulkan_freedreno.so'].update(mode=0o755),
                       lambda files: files['THIRD_PARTY_NOTICES.md'].update(sha256='short')):
            value = manifest()
            change(value['files'])
            with self.assertRaises(gpu.GPUProfileError):
                gpu.validate_manifest_a8xx(value)
        # The first package's manifest is not a second package, and the other way round.
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_manifest(manifest())

    def test_its_probes_report_is_accepted_and_each_difference_is_refused(self):
        self.assertEqual(gpu.validate_vulkan_probe_a8xx(marker(probe_result()), manifest(), kgsl()), probe_result())
        cases = {
            'the first format': dict(format=1), '32 bit': dict(pointer_bits=32), 'failed': dict(status='failed', failure_stage='wait'),
            'a stage on a pass': dict(failure_stage='wait'), 'another vendor': dict(vendor_id=0x10de),
            'a discrete device': dict(device_type=2), 'another driver': dict(driver_id=13),
            'another turnip version': dict(driver_version=26 << 22), 'the probe expects another version': dict(expected_driver_version=26 << 22),
            'kgsl not opened': dict(kgsl_opened=False), 'kgsl not read': dict(kgsl_read=False), 'kgsl not verified': dict(kgsl_verified=False),
            'chip not accepted': dict(chip_accepted=False), 'two devices': dict(physical_device_count=2),
            'vulkan names another chip': dict(device_id=0x44050000), 'a chip the package does not list': dict(device_id=0x44050a31, kgsl_chip_id=0x44050a31),
            'vulkan 1.1': dict(api_version=(1 << 22) | (1 << 12)), 'too slow': dict(elapsed_ms=60001),
            'not executed': dict(native_gpu_executed=False), 'fill not verified': dict(fill_verified=False),
            'part of the fill': dict(bytes_verified=4092), 'a flag as a number': dict(kgsl_read=1), 'a number as text': dict(device_id='x'),
            'a name with a control character': dict(device_name='a\tb'), 'a name too long': dict(driver_info='x' * 97),
            'a negative number': dict(elapsed_ms=-1), 'a stage that is not a word': dict(status='failed', failure_stage='x y'),
        }
        for name, change in cases.items():
            with self.subTest(name), self.assertRaises(gpu.GPUProfileError):
                gpu.validate_vulkan_probe_a8xx(marker(probe_result(**change)), manifest(), kgsl())
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_vulkan_probe_a8xx(marker({k: v for k, v in probe_result().items() if k != 'driver_info'}), manifest(), kgsl())
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_vulkan_probe_a8xx(marker(dict(probe_result(), extra=1)), manifest(), kgsl())
        # A probe built for another Turnip than the package's manifest names (both of its own numbers agree).
        other = (26 << 22) | (2 << 12) | 4
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_vulkan_probe_a8xx(marker(probe_result(driver_version=other, expected_driver_version=other)), manifest(), kgsl())
        # A chip KGSL, the probe and Vulkan all agree on, which the package's manifest does not list.
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_vulkan_probe_a8xx(marker(probe_result(device_id=0x44050a31, kgsl_chip_id=0x44050a31)),
                                           manifest(), kgsl(0x44050a31))
        # The chip read before the probe ran must be the chip the probe saw.
        for before in (kgsl(0x44050000), {'read': False, 'error': 'open_EACCES'}):
            with self.assertRaises(gpu.GPUProfileError):
                gpu.validate_vulkan_probe_a8xx(marker(probe_result()), manifest(), before)
        # The first probe's line is not a second probe's result, and neither check takes the other's.
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_vulkan_probe_a8xx('COH_VULKAN_GPU_PROBE_V1 ' + json.dumps(probe_result()) + '\n', manifest(), kgsl())
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_vulkan_probe(marker(probe_result()))


@unittest.skipUnless(HAVE_GUEST, 'the guest module is not in this partial checkout')
class AProbeThatFails(unittest.TestCase):
    def test_its_output_is_handed_back_only_when_the_caller_asks_for_it(self):
        with tempfile.TemporaryDirectory() as folder:
            context = base.Context(Path(folder), 30)
            context.event = mock.Mock()
            owner = SimpleNamespace(ctx=context)
            script = 'print("COH_VULKAN_GPU_PROBE_V2 {}"); raise SystemExit(1)'
            command = [sys.executable, '-c', script]
            self.assertEqual(gpu.run_probe(owner, 'second-probe', command, dict(os.environ), 5, accept_failure=True),
                             'COH_VULKAN_GPU_PROBE_V2 {}\n')
            with self.assertRaisesRegex(gpu.GPUProfileError, 'exited without success'):
                gpu.run_probe(owner, 'first-probe', command, dict(os.environ), 5)
            # Asking for a failed probe's output does not lift the time or the output bound.
            for label, text, timeout in (('slow', 'import time;time.sleep(2)', .1), ('loud', 'print("x"*70000)', 5)):
                with self.subTest(label), self.assertRaises(gpu.GPUProfileError):
                    gpu.run_probe(owner, label, [sys.executable, '-c', text], dict(os.environ), timeout, accept_failure=True)
            self.assertTrue(all(child.process.poll() is not None for child in context.children))


def second_archive(path, **changes):
    content = {name: ('second-' + name).encode() for name in gpu.MEMBERS - {gpu.MANIFEST}}
    files = {name: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                    'mode': 0o755 if name == 'coh-vulkan-gpu-probe' else 0o644} for name, raw in content.items()}
    document = manifest(files=files, **changes)
    content[gpu.MANIFEST] = json.dumps(document).encode()
    with zipfile.ZipFile(path, 'w') as archive:
        for name, raw in content.items():
            entry = zipfile.ZipInfo(name)
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, raw)
    return hashlib.sha256(path.read_bytes()).hexdigest(), document


def first_archive(path):
    content = {name: ('first-' + name).encode() for name in gpu.MEMBERS - {gpu.MANIFEST}}
    files = {name: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                    'mode': 0o755 if name == 'coh-vulkan-gpu-probe' else 0o644} for name, raw in content.items()}
    document = {'format': 1, 'role': 'client_hardware_renderer', 'repository_commit': 'a' * 40,
                'run_url': 'https://github.com/Russianranger/coh-android/actions/runs/123', 'mesa_version': '26.0.0',
                'mesa_source_sha256': gpu.MESA_SOURCE_SHA256, 'platform': 'linux-arm64-gnu-bookworm',
                'driver': 'turnip_kgsl', 'gpu': 'Adreno740', 'files': files, 'software_default': True,
                'physical_hardware_validated': False}
    content[gpu.MANIFEST] = json.dumps(document).encode()
    with zipfile.ZipFile(path, 'w') as archive:
        for name, raw in content.items():
            entry = zipfile.ZipInfo(name)
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, raw)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_probe_result():
    return {'format': 1, 'pointer_bits': 64, 'status': 'passed', 'failure_stage': '', 'vendor_id': 0x5143,
            'device_id': 0x43050a01, 'device_type': 1, 'api_version': (1 << 22) | (2 << 12), 'driver_version': 26 << 22,
            'driver_id': 18, 'native_gpu_executed': True, 'fill_verified': True, 'bytes_verified': 4096,
            'expected_bytes': 4096, 'elapsed_ms': 20, 'kgsl_chip_id': 0x43050a01, 'kgsl_verified': True}


@unittest.skipUnless(HAVE_GUEST, 'the guest module is not in this partial checkout')
class TheLaunch(unittest.TestCase):
    """apply_profile with both packages installed, as an APK of the odin3 branch installs them."""

    def setUp(self):
        self.build()

    def build(self):
        """A fresh install and a fresh session: each launch in the app gets its own numbered folder."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        assets, work = folder / 'assets', folder / 'diagnostic'
        assets.mkdir()
        work.mkdir()
        first = first_archive(assets / gpu.ARCHIVE)
        second, self.manifest = second_archive(assets / gpu.A8XX_ARCHIVE)
        report = {'asset_sha256': {gpu.ARCHIVE: first, gpu.A8XX_ARCHIVE: second},
                  'client_renderer_attribution': {'verified': True, 'client_executable_sha256': gpu.GAME_SHA256,
                                                  'repository_commit': gpu.GAME_SOURCE_COMMIT}}
        self.owner = SimpleNamespace(root=work, ctx=mock.Mock(report=report), client_renderer_attribution=True,
                                     client_executable_sha256=gpu.GAME_SHA256,
                                     args=SimpleNamespace(session_id=SESSION, assets=assets, wine=folder / 'wine',
                                                          wineserver=folder / 'wineserver'))
        self.baseline = {'COH_CLIENT_GPU_PROFILE': 'turnip', 'DISPLAY': ':101', 'WINEPREFIX': '/accepted-prefix',
                         'TU_DEBUG': 'inherited', 'GALLIUM_DRIVER': 'llvmpipe'}
        self.assets = assets

    def launch(self, chip, native, sysmem=None, wgl_calls=None):
        def wine(_owner, environment, executable, directory, receipt):
            if wgl_calls is not None:
                wgl_calls.append(dict(environment))
            return {'status': 'passed', 'passed': True, 'gl_renderer': 'zink Vulkan 1.3(Turnip Adreno (TM) 830)'}
        device = chip if isinstance(chip, dict) else kgsl(chip)
        environment = {key: value for key, value in os.environ.items() if key != gpu.A8XX_SYSMEM_ENV}
        if sysmem is not None:
            environment[gpu.A8XX_SYSMEM_ENV] = sysmem
        with (mock.patch.object(gpu, 'platform_is_arm64', return_value=True), mock.patch.object(base, 'arm64_elf'),
              mock.patch.object(base, 'verify_pe32'), mock.patch.object(gpu, 'read_kgsl_device', return_value=device),
              mock.patch.object(gpu, 'prune_probe_prefixes', return_value={}),
              mock.patch.object(gpu, 'run_probe', return_value=native) as ran,
              mock.patch.object(gpu, 'private_wgl_probe', side_effect=wine),
              mock.patch.dict(os.environ, environment, clear=True)):
            result = gpu.apply_profile(self.owner, dict(self.baseline), 'actual-coh-client')
        return result, self.owner.ctx.report['client_gpu_profile'], ran

    def test_an_adreno_830_gets_the_second_package_its_probe_and_its_checks(self):
        result, receipt, ran = self.launch(A830, marker(probe_result()))
        self.assertEqual((receipt['selected'], receipt['state'], receipt['fallback_reason']), ('turnip', 'selected_after_probes', None))
        self.assertEqual(receipt['archive_name'], 'hardware-renderer-a8xx.zip')
        self.assertEqual(receipt['archive_sha256'], self.owner.ctx.report['asset_sha256'][gpu.A8XX_ARCHIVE])
        self.assertEqual(receipt['manifest'], self.manifest)
        self.assertEqual(receipt['kgsl_device']['chip_id_hex'], '0x44050001')
        self.assertEqual(receipt['vulkan_probe'], probe_result())
        self.assertEqual(receipt['vulkan_probe_reported'], probe_result())
        self.assertEqual(receipt['a8xx'], {'experimental': True, 'physical_hardware_validated': False, 'mesa_version': '26.3.3',
                                           'environment_variable': 'COH_GPU_A8XX_SYSMEM', 'render_without_tile_memory': False})
        self.assertIs(receipt['hardware_acceleration_validated'], False)
        # The probe that ran is the second package's own file, and it may fail without an exception.
        command = ran.call_args.args[2]
        self.assertEqual(Path(command[0]).read_bytes(), b'second-coh-vulkan-gpu-probe')
        self.assertIs(ran.call_args.kwargs['accept_failure'], True)
        icd = json.loads(Path(result['VK_ICD_FILENAMES']).read_text())
        self.assertEqual(Path(icd['ICD']['library_path']).read_bytes(), b'second-libvulkan_freedreno.so')
        self.assertEqual((result['MESA_LOADER_DRIVER_OVERRIDE'], result['MESA_VK_WSI_DEBUG']), ('zink', 'sw'))
        self.assertNotIn('TU_DEBUG', result)
        self.assertNotIn('GALLIUM_DRIVER', result)

    def test_the_option_to_render_without_tile_memory_reaches_the_game_only_with_the_second_package(self):
        calls = []
        result, receipt, _ = self.launch(A830, marker(probe_result()), sysmem='1', wgl_calls=calls)
        self.assertEqual(result['TU_DEBUG'], 'sysmem')
        self.assertEqual(calls[0]['TU_DEBUG'], 'sysmem')      # the Windows probe is checked the way the game will run
        self.assertIs(receipt['a8xx']['render_without_tile_memory'], True)
        for value in ('0', 'true', ''):
            self.build()
            result, receipt, _ = self.launch(A830, marker(probe_result()), sysmem=value)
            self.assertEqual(receipt['selected'], 'turnip')
            self.assertNotIn('TU_DEBUG', result)
        self.build()
        result, receipt, _ = self.launch(0x43050a01, 'COH_VULKAN_GPU_PROBE_V1 ' + json.dumps(first_probe_result()) + '\n', sysmem='1')
        self.assertEqual(receipt['selected'], 'turnip')
        self.assertNotIn('TU_DEBUG', result)
        self.assertNotIn('a8xx', receipt)

    def test_the_thors_chip_keeps_the_first_package_and_its_checks_exactly(self):
        result, receipt, ran = self.launch(0x43050a01, 'COH_VULKAN_GPU_PROBE_V1 ' + json.dumps(first_probe_result()) + '\n')
        self.assertEqual((receipt['selected'], receipt['state'], receipt['archive_name']), ('turnip', 'selected_after_probes', 'hardware-renderer.zip'))
        self.assertEqual(receipt['manifest']['gpu'], 'Adreno740')
        self.assertEqual(receipt['vulkan_probe'], first_probe_result())
        self.assertNotIn('vulkan_probe_reported', receipt)
        self.assertEqual(Path(ran.call_args.args[2][0]).read_bytes(), b'first-coh-vulkan-gpu-probe')
        self.assertNotIn('accept_failure', ran.call_args.kwargs)
        # A second probe's line is not accepted for the first package.
        self.build()
        _, receipt, _ = self.launch(0x43050a01, marker(probe_result(device_id=0x43050a01, kgsl_chip_id=0x43050a01)))
        self.assertEqual((receipt['selected'], receipt['state']), ('software', 'software_fallback'))

    def test_a_chip_neither_package_names_falls_back_to_software_and_the_reason_names_the_chip(self):
        result, receipt, ran = self.launch(0x44050a31, marker(probe_result()))
        self.assertEqual((receipt['selected'], receipt['state']), ('software', 'software_fallback'))
        self.assertIn('No driver package for GPU chip 0x44050a31', receipt['fallback_reason'])
        self.assertIn('0x44050000, 0x44050001', receipt['fallback_reason'])
        self.assertEqual(receipt['kgsl_device']['chip_id'], 0x44050a31)
        ran.assert_not_called()                      # no probe, and so no Vulkan, on a chip nobody named
        self.assertEqual(result, self.baseline)

    def test_a_second_probe_that_fails_falls_back_and_its_own_report_is_kept(self):
        failed = probe_result(status='failed', failure_stage='wait', fill_verified=False, native_gpu_executed=False, bytes_verified=0)
        result, receipt, _ = self.launch(A830, marker(failed))
        self.assertEqual((receipt['selected'], receipt['state']), ('software', 'software_fallback'))
        self.assertIn('Native Vulkan check stopped at: wait (chip 0x44050001, driver "Mesa 26.3.3")', receipt['fallback_reason'])
        self.assertEqual(receipt['vulkan_probe_reported'], failed)
        self.assertNotIn('vulkan_probe', receipt)
        self.assertEqual(result, self.baseline)
        self.build()
        _, receipt, _ = self.launch(A830, 'no result line at all\n')
        self.assertEqual(receipt['state'], 'software_fallback')
        self.assertIsNone(receipt['vulkan_probe_reported'])

    def test_a_second_package_that_differs_from_its_checksum_or_is_not_one_is_never_used(self):
        self.owner.ctx.report['asset_sha256'][gpu.A8XX_ARCHIVE] = 'f' * 64
        _, receipt, ran = self.launch(A830, marker(probe_result()))
        self.assertEqual(receipt['state'], 'software_fallback')
        self.assertIn('differs from its current APK asset pin', receipt['fallback_reason'])
        ran.assert_not_called()
        self.build()
        self.owner.ctx.report['asset_sha256'][gpu.A8XX_ARCHIVE] = first_archive(self.assets / gpu.A8XX_ARCHIVE)
        _, receipt, ran = self.launch(A830, marker(probe_result()))
        self.assertEqual(receipt['state'], 'software_fallback')     # the first package under the second's name
        ran.assert_not_called()

    def test_without_the_second_package_or_without_kgsl_everything_is_as_before(self):
        del self.owner.ctx.report['asset_sha256'][gpu.A8XX_ARCHIVE]
        _, receipt, ran = self.launch(A830, marker(probe_result()))
        self.assertEqual(receipt['archive_name'], 'hardware-renderer.zip')
        self.assertEqual(receipt['state'], 'software_fallback')      # the first probe's check refuses the line
        self.assertEqual(Path(ran.call_args.args[2][0]).read_bytes(), b'first-coh-vulkan-gpu-probe')
        self.build()
        self.owner.ctx.report['asset_sha256'][gpu.A8XX_ARCHIVE] = 'b' * 64
        _, receipt, _ = self.launch({'format': 1, 'device': '/dev/kgsl-3d0', 'read': False, 'error': 'open_EACCES'}, marker(probe_result()))
        self.assertEqual(receipt['archive_name'], 'hardware-renderer.zip')
        self.assertEqual(receipt['kgsl_device']['error'], 'open_EACCES')

    def test_software_records_the_chip_and_opens_no_package(self):
        self.baseline['COH_CLIENT_GPU_PROFILE'] = 'software'
        with mock.patch.object(gpu, 'verify_archive', side_effect=AssertionError('Software opened a GPU package')):
            result, receipt, ran = self.launch(A830, marker(probe_result()))
        self.assertEqual((receipt['selected'], receipt['state'], receipt['fallback_reason']), ('software', 'software_default', None))
        self.assertEqual(receipt['kgsl_device']['chip_id_hex'], '0x44050001')
        self.assertNotIn('archive_name', receipt)
        ran.assert_not_called()
        self.assertEqual(result, self.baseline)


if __name__ == '__main__':
    unittest.main()
