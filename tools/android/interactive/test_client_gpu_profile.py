"""Execute opt-in archive/probe/fallback ownership and actual Android selection code."""
import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
import client_gpu_profile as gpu
import diagnostic as base
import game_device_diagnostic as device

JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
SESSION = '0123456789abcdef0123456789abcdef'


def native_result():
    return {'format': 1, 'pointer_bits': 64, 'status': 'passed', 'failure_stage': '',
        'vendor_id': 0x5143, 'device_id': 0x43050a01, 'device_type': 1, 'api_version': (1 << 22) | (2 << 12),
        'driver_version': 26 << 22, 'driver_id': 18, 'native_gpu_executed': True, 'fill_verified': True,
        'bytes_verified': 4096, 'expected_bytes': 4096, 'elapsed_ms': 20,
        'kgsl_chip_id': 0x43050a01, 'kgsl_verified': True}


def wgl_result():
    value = {'format': 2, 'pointer_bits': 32, 'scope': 'bounded_wgl_gpu_prerequisites', 'status': 'passed',
        'passed': True, 'failure': '', 'win32_error': 0, 'gl_error': 0, 'gl_vendor': 'Mesa',
        'gl_renderer': 'zink Vulkan 1.3(Turnip Adreno 740)', 'gl_version': '4.6 Mesa',
        'fp_max_local_parameters': 32, 'fp_max_temporaries': 17, 'fp_max_native_temporaries': 17}
    value['build_marker'] = 'COH_GPU_PROBE_BUILD:production'
    value.update({key: True for key in gpu.WGL_TRUE})
    value.update({key: False for key in gpu.AUTHORITY_FALSE})
    value.update(frontbuffer_readback=False, frontbuffer_gl_error=0,
        presentation_method='win32_screen_getpixel_two_patterns', presentation_sample_count=4,
        presentation_pattern_count=2, presentation_client_width=64, presentation_client_height=64,
        presentation_attempts_first=1, presentation_attempts_second=2, presentation_elapsed_ms_first=0,
        presentation_elapsed_ms_second=10,
        presented_pixels_first=[[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255]],
        presented_pixels_second=[[41, 93, 173], [211, 57, 99], [77, 201, 33], [163, 29, 227]])
    return value


def marker(prefix, value):
    return prefix + json.dumps(value) + '\n'


def archive_fixture(path, mutate=None, extras=None):
    content = {name: ('payload-' + name).encode() for name in gpu.MEMBERS - {gpu.MANIFEST}}
    files = {name: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                   'mode': 0o755 if name == 'coh-vulkan-gpu-probe' else 0o644}
             for name, raw in content.items()}
    manifest = {'format': 1, 'role': 'client_hardware_renderer', 'repository_commit': 'a' * 40,
        'run_url': 'https://github.com/Russianranger/coh-android/actions/runs/123',
        'mesa_version': '26.0.0', 'mesa_source_sha256': gpu.MESA_SOURCE_SHA256,
        'platform': 'linux-arm64-gnu-bookworm', 'driver': 'turnip_kgsl', 'gpu': 'Adreno740',
        'files': files, 'software_default': True, 'physical_hardware_validated': False}
    if mutate:
        mutate(manifest, content)
    content[gpu.MANIFEST] = json.dumps(manifest).encode()
    with zipfile.ZipFile(path, 'w') as archive:
        for name, raw in content.items():
            entry = zipfile.ZipInfo(name)
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, raw)
        for entry, raw in extras or []:
            archive.writestr(entry, raw)
    return hashlib.sha256(path.read_bytes()).hexdigest(), manifest


def make_owner(directory, requested='turnip'):
    assets = directory / 'assets'; assets.mkdir()
    work = directory / 'diagnostic'; work.mkdir()
    digest, _ = archive_fixture(assets / gpu.ARCHIVE)
    report = {'asset_sha256': {gpu.ARCHIVE: digest}, 'client_renderer_attribution': {
        'verified': True, 'client_executable_sha256': gpu.GAME_SHA256, 'repository_commit': gpu.GAME_SOURCE_COMMIT}}
    owner = SimpleNamespace(root=work, args=SimpleNamespace(session_id=SESSION, assets=assets,
        wine=directory / 'wine', wineserver=directory / 'wineserver'), ctx=mock.Mock(report=report),
        client_renderer_attribution=True, client_executable_sha256=gpu.GAME_SHA256)
    baseline = {'COH_CLIENT_GPU_PROFILE': requested, 'DISPLAY': ':101', 'WINEPREFIX': '/accepted-prefix',
        'COH_CLIENT_GRAPHICS_PROFILE': 'performance', 'COH_WINE_SESSION': 'original-token',
        'FEX_ROOTFS': '/retained-fex', 'COH_CLIENT_FRAME_TIMING': '1',
        'MESA_GL_VERSION_OVERRIDE': '9.9', 'GALLIUM_DRIVER': 'llvmpipe', 'LIBGL_ALWAYS_SOFTWARE': '1'}
    return owner, baseline


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def test_exact_closed_archive_and_private_modes_are_verified(self):
        path = self.directory / gpu.ARCHIVE; digest, manifest = archive_fixture(path)
        destination = self.directory / 'out'
        result = gpu.verify_archive(path, digest, destination)
        self.assertEqual(result['manifest'], manifest)
        self.assertEqual(result['archive_sha256'], digest)
        self.assertEqual({file.name for file in destination.iterdir()}, gpu.MEMBERS)
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o700)
        for name, pin in manifest['files'].items():
            self.assertEqual(stat.S_IMODE((destination / name).stat().st_mode), pin['mode'])
            self.assertEqual(hashlib.sha256((destination / name).read_bytes()).hexdigest(), pin['sha256'])

    def test_foreign_source_scope_modes_sizes_and_member_pins_are_rejected(self):
        mutations = [lambda m, c: m.update(mesa_source_sha256='f' * 64),
            lambda m, c: m.update(format=True), lambda m, c: m.update(physical_hardware_validated=True),
            lambda m, c: m.update(driver='llvmpipe'), lambda m, c: m.update(platform='android-bionic'),
            lambda m, c: m['files']['coh-gpu-probe.exe'].update(mode=0o755),
            lambda m, c: m['files']['coh-gpu-probe.exe'].update(bytes=True),
            lambda m, c: m['files']['coh-gpu-probe.exe'].update(sha256='e' * 64),
            lambda m, c: m['files'].pop('THIRD_PARTY_NOTICES.md')]
        for index, mutation in enumerate(mutations):
            path = self.directory / ('bad-' + str(index) + '.zip')
            digest, _ = archive_fixture(path, mutate=mutation)
            with self.subTest(index=index), self.assertRaises(gpu.GPUProfileError):
                gpu.verify_archive(path, digest, self.directory / ('out-' + str(index)))

    def test_missing_asset_pin_link_and_foreign_archive_bytes_are_rejected(self):
        path = self.directory / gpu.ARCHIVE; digest, _ = archive_fixture(path)
        for expected in (None, '', 'a' * 64):
            with self.subTest(expected=expected), self.assertRaises(gpu.GPUProfileError):
                gpu.verify_archive(path, expected, self.directory / 'out')
        link = self.directory / 'linked.zip'; link.symlink_to(path)
        with self.assertRaises(gpu.GPUProfileError): gpu.verify_archive(link, digest, self.directory / 'out')

    def test_duplicate_traversal_and_linked_members_are_rejected(self):
        for name in ('../escape', '/absolute', 'coh-gpu-probe.exe', 'extra-file'):
            path = self.directory / ('extra-' + str(len(name)) + '.zip')
            with mock.patch('warnings.warn'):
                digest, _ = archive_fixture(path, extras=[(name, b'bad')])
            with self.subTest(name=name), self.assertRaises(gpu.GPUProfileError):
                gpu.verify_archive(path, digest, self.directory / 'out')
        path = self.directory / 'link-member.zip'; _, manifest = archive_fixture(path)
        with zipfile.ZipFile(path) as archive: contents = {name: archive.read(name) for name in archive.namelist()}
        with zipfile.ZipFile(path, 'w') as archive:
            for name, raw in contents.items():
                entry = zipfile.ZipInfo(name)
                entry.external_attr = ((stat.S_IFLNK | 0o777) if name == 'coh-gpu-probe.exe' else stat.S_IFREG | 0o644) << 16
                archive.writestr(entry, raw)
        with self.assertRaises(gpu.GPUProfileError):
            gpu.verify_archive(path, hashlib.sha256(path.read_bytes()).hexdigest(), self.directory / 'out')

    def test_existing_destination_cannot_replace_prior_files(self):
        path = self.directory / gpu.ARCHIVE; digest, _ = archive_fixture(path)
        destination = self.directory / 'out'; destination.mkdir(); (destination / 'preserved').write_bytes(b'prior')
        with self.assertRaises(gpu.GPUProfileError): gpu.verify_archive(path, digest, destination)
        self.assertEqual((destination / 'preserved').read_bytes(), b'prior')


class ProbeTests(unittest.TestCase):
    def test_only_hardware_kgsl_turnip_with_real_fill_receipt_is_accepted(self):
        value = native_result()
        self.assertEqual(gpu.validate_vulkan_probe(marker(gpu.NATIVE_PREFIX, value)), value)
        for chip in (0x43050b00, 0x07040000, 0x070400ff):
            changed = dict(value, device_id=chip, kgsl_chip_id=chip)
            self.assertEqual(gpu.validate_vulkan_probe(marker(gpu.NATIVE_PREFIX, changed)), changed)

    def test_cpu_spoofing_raw_id_mismatch_partial_execution_and_untyped_native_fields_rejected(self):
        value = native_result()
        variants = [('device_type', 4), ('vendor_id', 0), ('device_id', 740), ('kgsl_chip_id', 0x43050b00),
            ('kgsl_verified', 1), ('driver_id', 13), ('driver_version', 25 << 22), ('api_version', 1),
            ('native_gpu_executed', False), ('fill_verified', 1), ('bytes_verified', 4095), ('elapsed_ms', 60001)]
        for key, bad in variants:
            with self.subTest(key=key), self.assertRaises(gpu.GPUProfileError):
                gpu.validate_vulkan_probe(marker(gpu.NATIVE_PREFIX, dict(value, **{key: bad})))
        for key, item in value.items():
            if type(item) is int:
                for bad in (True, float(item), -1):
                    with self.subTest(key=key, bad=bad), self.assertRaises(gpu.GPUProfileError):
                        gpu.validate_vulkan_probe(marker(gpu.NATIVE_PREFIX, dict(value, **{key: bad})))

    def test_complete_real_win32_pixel_capability_receipt_required_without_game_authority(self):
        value = wgl_result(); self.assertEqual(gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, value)), value)
        for key in gpu.WGL_TRUE:
            for bad in (False, 1, 1.0, None):
                with self.subTest(key=key, bad=bad), self.assertRaises(gpu.GPUProfileError):
                    gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, dict(value, **{key: bad})))
        for key in gpu.AUTHORITY_FALSE:
            with self.subTest(key=key), self.assertRaises(gpu.GPUProfileError):
                gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, dict(value, **{key: True})))
        for key, bad in [('fp_max_native_temporaries', 16), ('fp_max_temporaries', 16),
                ('fp_max_local_parameters', 31), ('pointer_bits', True), ('win32_error', 1), ('gl_error', 1),
                ('gl_renderer', 'zink llvmpipe'), ('gl_renderer', 'lavapipe'), ('gl_renderer', 'Adreno 740')]:
            with self.subTest(key=key, bad=bad), self.assertRaises(gpu.GPUProfileError):
                gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, dict(value, **{key: bad})))
        with self.assertRaises(gpu.GPUProfileError):
            gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, dict(value, build_marker='COH_GPU_PROBE_BUILD:host_fixture')))

    def test_duplicate_json_duplicate_marker_incomplete_and_oversized_output_fail_closed(self):
        valid = marker(gpu.WGL_PREFIX, wgl_result())
        cases = [valid + valid, '', valid[:-2], valid.replace('"format": 2', '"format": 2, "format": 2'),
                 'x' * (gpu.PROBE_OUTPUT_LIMIT + 1) + valid]
        for output in cases:
            with self.subTest(size=len(output)), self.assertRaises((gpu.GPUProfileError, ValueError)):
                gpu.validate_wgl_probe(output)

    def test_front_readback_is_diagnostic_and_two_presented_patterns_are_required(self):
        value = wgl_result()
        for front, error in ((False, 0), (False, 0x502), (True, 0)):
            result = dict(value, frontbuffer_readback=front, frontbuffer_gl_error=error)
            self.assertEqual(gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, result)), result)
        variants = [('presentation_method', 'gl_readpixels_front'), ('presentation_sample_count', True),
            ('presentation_sample_count', 3), ('presentation_pattern_count', 1),
            ('presentation_client_width', 63), ('presentation_client_height', 65),
            ('presentation_attempts_first', 0), ('presentation_attempts_second', 101),
            ('presentation_elapsed_ms_first', -1), ('presentation_elapsed_ms_second', 2001),
            ('presentation_elapsed_ms_first', True), ('frontbuffer_gl_error', True),
            ('frontbuffer_gl_error', -1), ('frontbuffer_gl_error', 0x100000000),
            ('frontbuffer_readback', 1), ('presented_pixels_first', []),
            ('presented_pixels_second', value['presented_pixels_first']),
            ('presented_pixels_first', [[0, 0, 0]] * 4),
            ('presented_pixels_first', list(reversed(value['presented_pixels_first']))),
            ('presented_pixels_first', [[255, True, 0]] + value['presented_pixels_first'][1:]),
            ('presented_pixels_first', [[258, 0, 0]] + value['presented_pixels_first'][1:]),
            ('presented_pixels_second', [[41, 93, 169]] + value['presented_pixels_second'][1:]),
            ('presented_pixels_second', [[41, 93, 173, 255]] + value['presented_pixels_second'][1:])]
        for key, wrong in variants:
            with self.subTest(key=key, wrong=wrong), self.assertRaises(gpu.GPUProfileError):
                gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, dict(value, **{key: wrong})))
        for key in ('presented_pixels_first', 'presentation_method', 'frontbuffer_gl_error'):
            changed = dict(value); del changed[key]
            with self.subTest(missing=key), self.assertRaises(gpu.GPUProfileError):
                gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, changed))
        for old in (marker('COH_GPU_PROBE_V1 ', dict(value, format=1)),
                    marker(gpu.WGL_PREFIX, dict(value, format=1))):
            with self.assertRaises(gpu.GPUProfileError): gpu.validate_wgl_probe(old)

    def test_failed_prerequisite_reports_original_bounded_failure_stage(self):
        failed = dict(wgl_result(), status='failed', passed=False, win32_error=5,
                      presented_pattern_second=False, presented_readback=False,
                      failure='post_swap_presented_pattern_second')
        for stage in ('post_swap_frontbuffer_readback', 'post_swap_presented_pattern_second'):
            with self.subTest(stage=stage), self.assertRaisesRegex(gpu.GPUProfileError, stage):
                gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, dict(failed, failure=stage)))
        for failure in ('x' * 129, 'stage\nunsafe', 7):
            with self.subTest(failure=failure), self.assertRaisesRegex(gpu.GPUProfileError, 'invalid_result'):
                gpu.validate_wgl_probe(marker(gpu.WGL_PREFIX, dict(failed, failure=failure)))


class PolicyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.owner, self.baseline = make_owner(self.directory)

    def test_software_default_never_reads_driver_or_starts_probe_and_keeps_exact_environment(self):
        self.baseline['COH_CLIENT_GPU_PROFILE'] = 'software'
        before = copy.deepcopy(self.baseline)
        with mock.patch.object(gpu, 'verify_archive', side_effect=AssertionError('Software opened GPU archive')):
            for label in ('actual-coh-client', 'actual-coh-client-retry'):
                self.assertEqual(gpu.apply_profile(self.owner, self.baseline, label), before)
        self.owner.ctx.start.assert_not_called()
        self.assertEqual(self.baseline, before)
        self.assertEqual(self.owner.ctx.report['client_gpu_profile']['state'], 'software_default')

    def test_candidate_clears_all_forcing_flags_only_on_its_clone(self):
        baseline = dict(self.baseline, MESA_GLSL_VERSION_OVERRIDE='9.9', LIBGL_KOPPER_DISABLE='1',
            TU_FORCE_GPU_ID='FD740', MESA_VK_DEVICE_SELECT='fake', VK_INSTANCE_LAYERS='fake',
            ZINK_DEBUG='fake', __GLX_VENDOR_LIBRARY_NAME='fake', LP_NUM_THREADS='1')
        before = dict(baseline)
        candidate = gpu.candidate_environment(baseline, '/owned/icd.json')
        for key in ('MESA_GLSL_VERSION_OVERRIDE', 'MESA_GL_VERSION_OVERRIDE', 'LIBGL_KOPPER_DISABLE',
                'TU_FORCE_GPU_ID', 'MESA_VK_DEVICE_SELECT', 'VK_INSTANCE_LAYERS', 'ZINK_DEBUG',
                '__GLX_VENDOR_LIBRARY_NAME', 'LP_NUM_THREADS', 'GALLIUM_DRIVER', 'LIBGL_ALWAYS_SOFTWARE'):
            self.assertNotIn(key, candidate)
        self.assertEqual(candidate['MESA_LOADER_DRIVER_OVERRIDE'], 'zink')
        self.assertEqual(candidate['MESA_VK_WSI_DEBUG'], 'sw')
        self.assertEqual(candidate['VK_DRIVER_FILES'], candidate['VK_ICD_FILENAMES'])
        for key in ('DISPLAY', 'WINEPREFIX', 'FEX_ROOTFS', 'COH_CLIENT_GRAPHICS_PROFILE', 'COH_CLIENT_FRAME_TIMING'):
            self.assertEqual(candidate[key], baseline[key])
        self.assertEqual(baseline, before)

    def test_qualified_initial_and_retry_require_both_probes_and_return_the_owned_environment(self):
        before = copy.deepcopy(self.baseline)
        def wine(_owner, environment, executable, directory, receipt):
            self.assertEqual(environment['WINEPREFIX'], '/accepted-prefix')
            self.assertEqual(executable.name, 'coh-gpu-probe.exe')
            receipt['probe_cleanup_safe'] = True
            return wgl_result()
        with (mock.patch.object(gpu, 'platform_is_arm64', return_value=True),
                mock.patch.object(base, 'arm64_elf'), mock.patch.object(base, 'verify_pe32'),
                mock.patch.object(gpu, 'run_probe', return_value=marker(gpu.NATIVE_PREFIX, native_result())) as native,
                mock.patch.object(gpu, 'private_wgl_probe', side_effect=wine) as wgl):
            for label in ('actual-coh-client', 'actual-coh-client-retry'):
                candidate = gpu.apply_profile(self.owner, self.baseline, label)
                receipt = self.owner.ctx.report['client_gpu_profile']
                self.assertEqual(receipt['selected'], 'turnip'); self.assertEqual(receipt['launch_label'], label)
                self.assertEqual(receipt['session_id'], SESSION)
                self.assertEqual(candidate['MESA_LOADER_DRIVER_OVERRIDE'], 'zink')
                for flag in ('game_rendering_validated', 'hardware_acceleration_validated', 'physical_fps_improvement_validated'):
                    self.assertIs(receipt[flag], False)
            self.assertEqual(native.call_count, 2); self.assertEqual(wgl.call_count, 2)
        self.assertEqual(self.baseline, before)
        self.assertNotEqual(self.owner.ctx.report['client_gpu_profile_attempts'][0]['candidate_environment']['VK_DRIVER_FILES'],
                            self.owner.ctx.report['client_gpu_profile_attempts'][1]['candidate_environment']['VK_DRIVER_FILES'])

    def test_rejected_native_or_gl_prerequisite_returns_fresh_unchanged_software_before_game(self):
        for phase in ('native', 'wgl'):
            directory = self.directory / phase; directory.mkdir(); owner, baseline = make_owner(directory)
            before = dict(baseline)
            with (mock.patch.object(gpu, 'platform_is_arm64', return_value=True),
                    mock.patch.object(base, 'arm64_elf'), mock.patch.object(base, 'verify_pe32'),
                    mock.patch.object(gpu, 'run_probe', return_value=marker(gpu.NATIVE_PREFIX,
                        dict(native_result(), device_type=4) if phase == 'native' else native_result())),
                    mock.patch.object(gpu, 'private_wgl_probe', side_effect=gpu.GPUProfileError('Unsupported GL'))):
                fallback = gpu.apply_profile(owner, baseline, 'actual-coh-client')
            self.assertEqual(fallback, before); self.assertIsNot(fallback, baseline)
            self.assertEqual(owner.ctx.report['client_gpu_profile']['state'], 'software_fallback')
            self.assertTrue(owner.ctx.report['client_gpu_profile']['fallback_reason'])
            owner.ctx.start.assert_not_called(); self.assertEqual(baseline, before)

    def test_cancellation_and_unproved_cleanup_cannot_return_fallback(self):
        for failure in (gpu.GPUCleanupError('Unsafe'), base.Cancelled('Stop')):
            with (mock.patch.object(gpu, 'platform_is_arm64', return_value=True),
                    mock.patch.object(gpu, 'verify_archive', side_effect=failure)):
                self.owner.ctx.check.side_effect = base.Cancelled('Stop') if isinstance(failure, base.Cancelled) else None
                with self.assertRaises(type(failure)): gpu.apply_profile(self.owner, self.baseline, 'actual-coh-client')
            self.owner.ctx.start.assert_not_called()

    def test_missing_current_game_producer_cannot_enable_gpu(self):
        for value in (False, True, 1, '1'):
            self.owner.client_renderer_attribution = value
            self.owner.ctx.report['client_renderer_attribution']['verified'] = 1
            fallback = gpu.apply_profile(self.owner, self.baseline, 'actual-coh-client')
            self.assertEqual(fallback, self.baseline)
            self.assertEqual(self.owner.ctx.report['client_gpu_profile']['selected'], 'software')
        self.owner.ctx.start.assert_not_called()

    def test_foreign_game_source_or_game_bytes_cannot_enable_gpu(self):
        for key, wrong in (('repository_commit', 'f' * 40), ('client_executable_sha256', 'e' * 64)):
            prior = dict(self.owner.ctx.report['client_renderer_attribution'])
            self.owner.ctx.report['client_renderer_attribution'][key] = wrong
            with mock.patch.object(gpu, 'verify_archive', side_effect=AssertionError('Foreign Game opened GPU payload')):
                self.assertEqual(gpu.apply_profile(self.owner, self.baseline, 'actual-coh-client'), self.baseline)
            self.owner.ctx.report['client_renderer_attribution'] = prior
        self.owner.ctx.start.assert_not_called()

    def test_created_payloads_retained_while_game_lives_then_removed_after_owned_cleanup(self):
        self.owner.cleanup_status = {'owned_processes_reaped': False}
        directory = self.owner.root / ('gpu-profile-' + SESSION + '-1')
        directory.mkdir(); (directory / 'driver').write_bytes(b'owned payload')
        gpu.record_directory(self.owner, directory)
        self.assertEqual(gpu.cleanup_directories(self.owner), [])
        self.assertTrue(directory.exists())
        self.owner.cleanup_status['owned_processes_reaped'] = True
        self.assertEqual(gpu.cleanup_directories(self.owner), [])
        self.assertFalse(directory.exists())

    def test_partially_extracted_payload_failure_is_owned_and_removed_after_process_cleanup(self):
        archive = self.owner.args.assets / gpu.ARCHIVE
        digest, _ = archive_fixture(archive, mutate=lambda manifest, content:
            manifest['files']['coh-gpu-probe.exe'].update(sha256='e' * 64))
        self.owner.ctx.report['asset_sha256'][gpu.ARCHIVE] = digest
        with mock.patch.object(gpu, 'platform_is_arm64', return_value=True):
            self.assertEqual(gpu.apply_profile(self.owner, self.baseline, 'actual-coh-client'), self.baseline)
        self.assertEqual(len(self.owner.gpu_profile_directories), 1)
        self.owner.cleanup_status = {'owned_processes_reaped': True}
        self.assertEqual(gpu.cleanup_directories(self.owner), [])
        self.assertFalse(self.owner.gpu_profile_directories[0][0].exists())

    def test_replaced_or_linked_payload_directory_cannot_delete_unowned_files(self):
        directory = self.owner.root / ('gpu-profile-' + SESSION + '-1'); directory.mkdir()
        gpu.record_directory(self.owner, directory)
        renamed = self.owner.root / 'original'; directory.rename(renamed)
        external = self.directory / 'preserved'; external.mkdir(); (external / 'data').write_bytes(b'keep')
        directory.symlink_to(external, target_is_directory=True)
        self.owner.cleanup_status = {'owned_processes_reaped': True}
        self.assertTrue(gpu.cleanup_directories(self.owner))
        self.assertEqual((external / 'data').read_bytes(), b'keep'); self.assertTrue(renamed.exists())

    def test_native_probe_stop_exception_or_open_reader_is_fatal_and_still_recorded(self):
        for stop_raises in (False, True):
            child = mock.Mock(started=0, output=bytearray(), overflow=False)
            child.process.poll.return_value = None
            child.reader.is_alive.return_value = True; child.writer.is_alive.return_value = False
            if stop_raises: child.stop.side_effect = RuntimeError('stop failed')
            owner = SimpleNamespace(ctx=mock.Mock())
            owner.ctx.start.return_value = child
            with self.subTest(stop_raises=stop_raises), self.assertRaises(gpu.GPUCleanupError):
                gpu.run_probe(owner, 'native-stop-unproved', ['/pinned/probe'], {}, 0)
            child.stop.assert_called_once(); owner.ctx.record.assert_called_once_with(child, refresh=True)

    def test_actual_owned_process_output_timeout_and_nonzero_exit_are_recorded_and_reaped(self):
        context = base.Context(self.directory, 30)
        context.event = mock.Mock()
        owner = SimpleNamespace(ctx=context)
        self.assertEqual(gpu.run_probe(owner, 'success', [sys.executable, '-c', 'print("actual")'], dict(os_environment()), 2), 'actual\n')
        for label, script, timeout in [('failure', 'raise SystemExit(7)', 2),
                ('overflow', 'print("x"*70000)', 2), ('timeout', 'import time;time.sleep(2)', .1)]:
            with self.subTest(label=label), self.assertRaises(gpu.GPUProfileError):
                gpu.run_probe(owner, label, [sys.executable, '-c', script], dict(os_environment()), timeout)
        self.assertTrue(all(child.process.poll() is not None and not child.reader.is_alive() and not child.writer.is_alive()
                            for child in context.children))
        self.assertEqual(len(context.report['processes']), 4)

    def test_wine_leader_exit_does_not_wait_for_initialization_services_stdout(self):
        context = base.Context(self.directory, 30); context.event = mock.Mock()
        owner = SimpleNamespace(ctx=context)
        script = 'import subprocess,sys;subprocess.Popen([sys.executable,"-c","import time;time.sleep(3)"]);print("probe done")'
        try:
            child = gpu.run_probe(owner, 'cold-prefix-stdout', [sys.executable, '-c', script],
                                  os_environment(), 1, allow_background_output=True)
            self.assertEqual(child.process.poll(), 0)
            self.assertTrue(child.reader.is_alive())
            self.assertEqual(child.text(), 'probe done\n')
            self.assertTrue(child.completion['output_capture_open'])
            self.assertLess(child.completion['elapsed_seconds'], 1)
        finally:
            for owned in context.children: owned.stop()
        self.assertTrue(all(not owned.reader.is_alive() for owned in context.children))

    def test_nonzero_wine_leader_with_escaped_output_worker_falls_back_after_private_cleanup(self):
        failed = dict(wgl_result(), status='failed', passed=False, win32_error=5,
            failure='post_swap_presented_pattern_second', presented_pattern_second=False,
            presented_readback=False)
        script = self.directory / 'wine-fixture.py'
        worker_file = self.directory / 'fixture-worker.pid'
        script.write_text('import pathlib,subprocess,sys\n'
            'worker=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)"],start_new_session=True)\n'
            'pathlib.Path(' + repr(str(worker_file)) + ').write_text(str(worker.pid))\n'
            'print(' + repr(marker(gpu.WGL_PREFIX, failed)) + ',end="",flush=True)\n'
            'raise SystemExit(10)\n')
        context = base.Context(self.owner.root, 30); context.event = mock.Mock()
        context.report.update(self.owner.ctx.report)
        self.owner.ctx = context; self.owner.args.wine = Path(sys.executable)
        context.run = mock.Mock(return_value={'exit_code': 0})
        baseline = dict(os_environment(), **self.baseline)
        original_run, original_private = gpu.run_probe, gpu.private_wgl_probe
        def run(owner, label, command, environment, timeout, **keywords):
            if label == 'gpu-native-vulkan-prerequisites':
                return marker(gpu.NATIVE_PREFIX, native_result())
            return original_run(owner, label, command, environment, timeout, **keywords)
        def private(owner, environment, _executable, directory, receipt):
            return original_private(owner, environment, script, directory, receipt)
        try:
            with (mock.patch.object(gpu, 'platform_is_arm64', return_value=True),
                    mock.patch.object(base, 'arm64_elf'), mock.patch.object(base, 'verify_pe32'),
                    mock.patch.object(base, 'windows_path', side_effect=str),
                    mock.patch.object(gpu, 'run_probe', side_effect=run),
                    mock.patch.object(gpu, 'private_wgl_probe', side_effect=private)):
                result = gpu.apply_profile(self.owner, baseline, 'actual-coh-client')
            receipt = context.report['client_gpu_profile']
            self.assertEqual(result, baseline)
            self.assertEqual(receipt['state'], 'software_fallback')
            self.assertIs(receipt['probe_cleanup_safe'], True)
            self.assertEqual(receipt['wine_probe_leader_exit_code'], 10)
            self.assertEqual(receipt['wine_gl_probe'], failed)
            self.assertEqual(receipt['wine_probe_failure_stage'], failed['failure'])
            self.assertIn(failed['failure'], receipt['fallback_reason'])
            self.assertIs(receipt['probe_process_cleanup']['complete'], True)
            child = context.children[0]
            self.assertIs(child.forced_stop, False)
            self.assertFalse(child.reader.is_alive()); self.assertFalse(child.writer.is_alive())
            self.assertIs(child.completion['private_prefix_shutdown_and_output_eof'], True)
            self.assertTrue(context.report['processes'][0]['output_capture_closed'])
            prefix = context.run.call_args.kwargs['env']['WINEPREFIX']
            self.assertNotEqual(prefix, baseline['WINEPREFIX']); self.assertFalse(Path(prefix).exists())
            self.assertNotEqual(context.run.call_args.kwargs['env']['COH_WINE_SESSION'], baseline['COH_WINE_SESSION'])
            self.assertNotEqual(context.run.call_args.kwargs['env']['COH_WINE_SESSION'], 'original-token')
            context.run.assert_called_once()
            self.assertEqual(context.run.call_args.args[:2],
                ('gpu-probe-prefix-stop', [self.owner.args.wineserver, '-k']))
        finally:
            # Fixture-only emergency cleanup, in case an assertion exposes a
            # regression before the real token owner finishes its shutdown.
            if worker_file.exists():
                import os, signal
                try: os.kill(int(worker_file.read_text()), signal.SIGKILL)
                except ProcessLookupError: pass
            for child in context.children: child.stop()

    def test_isolated_wine_prefix_token_and_descendant_cleanup_never_touch_game_prefix(self):
        directory = self.directory / 'probe'; directory.mkdir()
        tokens = {'COH_WINE_SESSION': 'probe-only-token'}
        process_owner = mock.Mock(environment=tokens, receipt={'complete': True, 'remaining': 0})
        self.owner.ctx.secrets = []
        self.owner.ctx.run.return_value = {'exit_code': 0}
        receipt = {'probe_cleanup_safe': True}
        child = SimpleNamespace(reader=mock.Mock(), writer=mock.Mock(), process=mock.Mock(), output=bytearray(),
                                overflow=False, completion={'output_capture_open': True},
                                text=lambda: marker(gpu.WGL_PREFIX, wgl_result()))
        child.process.poll.return_value = 0
        child.reader.is_alive.return_value = False; child.writer.is_alive.return_value = False
        with (mock.patch.object(device, 'DeviceWineProcessOwner', return_value=process_owner),
                mock.patch.object(gpu, 'run_probe', return_value=child) as probe):
            result = gpu.private_wgl_probe(self.owner, self.baseline, directory / 'coh-gpu-probe.exe', directory, receipt)
        environment = probe.call_args.args[3]
        self.assertEqual(environment['WINEPREFIX'], str(directory / 'wineprefix'))
        self.assertEqual(environment['COH_WINE_SESSION'], 'probe-only-token')
        self.assertEqual(self.baseline['WINEPREFIX'], '/accepted-prefix')
        self.assertEqual(self.baseline['COH_WINE_SESSION'], 'original-token')
        self.assertFalse((directory / 'wineprefix').exists())
        process_owner.cleanup.assert_called_once(); self.assertIs(receipt['probe_cleanup_safe'], True)
        self.assertEqual(result, wgl_result())

    def test_nonzero_private_probe_cleanup_ownercheck_and_output_bounds_remain_fatal(self):
        failed = dict(wgl_result(), status='failed', passed=False, failure='post_swap_presented_pattern_second',
                      presented_pattern_second=False, presented_readback=False)
        output = marker(gpu.WGL_PREFIX, failed)
        for scenario in ('owner_failure', 'prefix_stop_failure', 'reader_open', 'writer_open',
                         'leader_live', 'owner_check'):
            directory = self.directory / scenario; directory.mkdir()
            owner = SimpleNamespace(ctx=mock.Mock(secrets=[], report={}), args=self.owner.args)
            owner.ctx.run.return_value = {'exit_code': 1 if scenario == 'prefix_stop_failure' else 0}
            process_owner = mock.Mock(environment={'COH_WINE_SESSION': 'private-token'},
                                      receipt={'complete': scenario != 'owner_failure'})
            if scenario == 'owner_failure':
                process_owner.cleanup.side_effect = base.DiagnosticError('Cannot verify Wine descendant ownership')
            child = SimpleNamespace(reader=mock.Mock(), writer=mock.Mock(), process=mock.Mock(),
                output=bytearray(output.encode()), overflow=False,
                completion={'output_capture_open': True}, text=lambda: output)
            child.process.poll.return_value = None if scenario == 'leader_live' else 10
            child.reader.is_alive.return_value = scenario == 'reader_open'
            child.writer.is_alive.return_value = scenario == 'writer_open'
            if scenario == 'owner_check': owner.ctx.check.side_effect = base.Cancelled('Stop requested')
            receipt = {'probe_cleanup_safe': True}
            with (self.subTest(scenario=scenario),
                    mock.patch.object(device, 'DeviceWineProcessOwner', return_value=process_owner),
                    mock.patch.object(gpu, 'run_probe', return_value=child)):
                expected = base.Cancelled if scenario == 'owner_check' else gpu.GPUCleanupError
                with self.assertRaises(expected):
                    gpu.private_wgl_probe(owner, self.baseline, directory / 'probe.exe', directory, receipt)
            self.assertEqual(receipt['probe_cleanup_safe'], scenario == 'owner_check')
            self.assertEqual(receipt['wine_probe_leader_exit_code'], None if scenario == 'leader_live' else 10)
            self.assertEqual(receipt['wine_gl_probe'], failed)
            self.assertEqual(receipt['wine_probe_failure_stage'], failed['failure'])
            self.assertEqual(owner.ctx.run.call_args.kwargs['env']['WINEPREFIX'], str(directory / 'wineprefix'))
            self.assertNotEqual(owner.ctx.run.call_args.kwargs['env']['WINEPREFIX'], '/accepted-prefix')

    def test_private_probe_ordinary_timeout_and_oversized_result_reject_only_after_cleanup(self):
        output = marker(gpu.WGL_PREFIX, wgl_result())
        for scenario in ('timeout', 'oversized_output', 'global_overflow'):
            directory = self.directory / scenario; directory.mkdir()
            owner = SimpleNamespace(ctx=mock.Mock(secrets=[], report={}), args=self.owner.args)
            owner.ctx.run.return_value = {'exit_code': 0}
            process_owner = mock.Mock(environment={'COH_WINE_SESSION': 'private-token'}, receipt={'complete': True})
            pending = gpu.GPUProfileError('GPU probe timed out: gpu-wine-prerequisites') if scenario == 'timeout' else None
            child = SimpleNamespace(reader=mock.Mock(), writer=mock.Mock(), process=mock.Mock(),
                output=bytearray((output + ('x' * gpu.PROBE_OUTPUT_LIMIT if scenario != 'timeout' else '')).encode()),
                overflow=scenario == 'global_overflow', completion={'output_capture_open': True},
                gpu_probe_error=pending, text=lambda: output)
            child.process.poll.return_value = -15
            child.reader.is_alive.return_value = False; child.writer.is_alive.return_value = False
            if scenario == 'global_overflow':
                owner.ctx.check.side_effect = base.DiagnosticError('Owned process exceeded output bound')
            receipt = {'probe_cleanup_safe': True}
            with (self.subTest(scenario=scenario),
                    mock.patch.object(device, 'DeviceWineProcessOwner', return_value=process_owner),
                    mock.patch.object(gpu, 'run_probe', return_value=child)):
                expected = base.DiagnosticError if scenario == 'global_overflow' else gpu.GPUProfileError
                with self.assertRaises(expected) as raised:
                    gpu.private_wgl_probe(owner, self.baseline, directory / 'probe.exe', directory, receipt)
            self.assertIs(receipt['probe_cleanup_safe'], True)
            self.assertIs(child.completion['private_prefix_shutdown_and_output_eof'], True)
            self.assertFalse((directory / 'wineprefix').exists())
            if pending is not None:
                self.assertIs(raised.exception, pending)
                self.assertEqual(receipt['wine_probe_execution_failure']['message'], str(pending))
            else: self.assertNotIn('wine_gl_probe', receipt)

    def test_private_probe_timeout_keeps_child_for_owned_prefix_shutdown(self):
        context = base.Context(self.directory, 30); context.event = mock.Mock()
        owner = SimpleNamespace(ctx=context)
        child = gpu.run_probe(owner, 'bounded-wgl-timeout',
            [sys.executable, '-c', 'import time;time.sleep(30)'], os_environment(), .1,
            allow_background_output=True)
        try:
            self.assertIsInstance(child.gpu_probe_error, gpu.GPUProfileError)
            self.assertIn('timed out', str(child.gpu_probe_error))
            self.assertIsNone(child.process.poll())
            self.assertIs(child.forced_stop, False)
            self.assertTrue(child.reader.is_alive())
            self.assertEqual(child.completion['policy'], 'private_prefix_shutdown_after_probe_failure')
        finally: child.stop()

    def test_one_shot_cancellation_and_health_check_failures_cannot_be_downgraded(self):
        for index, failure in enumerate((base.Cancelled('Stop'), base.DiagnosticError('Server health failed'),
                                         base.DiagnosticError('Overall diagnostic deadline exceeded'))):
            directory = self.directory / ('health-' + str(index)); directory.mkdir()
            owner, baseline = make_owner(directory)
            owner.ctx.secrets = []; owner.ctx.run.return_value = {'exit_code': 0}
            owner.ctx.check.side_effect = [failure, None]
            process_owner = mock.Mock(environment={'COH_WINE_SESSION': 'private-token'}, receipt={'complete': True})
            child = SimpleNamespace(reader=mock.Mock(), writer=mock.Mock(), process=mock.Mock(),
                output=bytearray(marker(gpu.WGL_PREFIX, wgl_result()).encode()), overflow=False,
                completion={'output_capture_open': True}, text=lambda: marker(gpu.WGL_PREFIX, wgl_result()))
            child.process.poll.return_value = 0
            child.reader.is_alive.return_value = False; child.writer.is_alive.return_value = False
            with (self.subTest(failure=failure), mock.patch.object(gpu, 'platform_is_arm64', return_value=True),
                    mock.patch.object(base, 'arm64_elf'), mock.patch.object(base, 'verify_pe32'),
                    mock.patch.object(device, 'DeviceWineProcessOwner', return_value=process_owner),
                    mock.patch.object(gpu, 'run_probe', side_effect=[marker(gpu.NATIVE_PREFIX, native_result()), child]),
                    self.assertRaises(type(failure)) as raised):
                gpu.apply_profile(owner, baseline, 'actual-coh-client')
            self.assertIs(raised.exception, failure)
            owner.ctx.check.assert_called_once()
            self.assertIs(owner.ctx.report['client_gpu_profile']['probe_cleanup_safe'], True)
            self.assertNotEqual(owner.ctx.report['client_gpu_profile']['state'], 'software_fallback')

    def test_replaced_prefix_never_directs_initial_or_final_shutdown_at_unowned_directory(self):
        for replacement in ('symlink', 'inode'):
            directory = self.directory / replacement; directory.mkdir()
            external = directory / 'accepted-prefix'; external.mkdir(); (external / 'keep').write_text('saved data')
            owner = SimpleNamespace(ctx=mock.Mock(secrets=[], report={}), args=self.owner.args)
            owner.ctx.run.return_value = {'exit_code': 0}
            process_owner = mock.Mock(environment={'COH_WINE_SESSION': 'private-token'}, receipt={'complete': True})
            child = SimpleNamespace(reader=mock.Mock(), writer=mock.Mock(), process=mock.Mock(),
                output=bytearray(marker(gpu.WGL_PREFIX, wgl_result()).encode()), overflow=False,
                completion={'output_capture_open': False}, text=lambda: marker(gpu.WGL_PREFIX, wgl_result()))
            child.process.poll.return_value = 0
            child.reader.is_alive.return_value = False; child.writer.is_alive.return_value = False
            def replace(*_args, **_keywords):
                prefix = directory / 'wineprefix'; prefix.rename(directory / 'original-prefix')
                if replacement == 'symlink': prefix.symlink_to(external, target_is_directory=True)
                else: prefix.mkdir(); (prefix / 'keep').write_text('unowned prefix')
                return child
            receipt = {'probe_cleanup_safe': True}
            with (self.subTest(replacement=replacement),
                    mock.patch.object(device, 'DeviceWineProcessOwner', return_value=process_owner),
                    mock.patch.object(gpu, 'run_probe', side_effect=replace),
                    self.assertRaisesRegex(gpu.GPUCleanupError, 'prefix changed')):
                gpu.private_wgl_probe(owner, self.baseline, directory / 'probe.exe', directory, receipt)
            owner.ctx.run.assert_not_called(); self.assertIs(receipt['probe_cleanup_safe'], False)
            self.assertTrue(gpu.cleanup_probes(owner))
            owner.ctx.run.assert_not_called(); self.assertIs(receipt['probe_cleanup_safe'], False)
            process_owner.cleanup.assert_called_once()
            self.assertEqual((external / 'keep').read_text(), 'saved data')
            self.assertTrue((directory / 'original-prefix').exists())

    def test_success_receipt_with_nonzero_leader_is_rejected_after_proven_cleanup(self):
        directory = self.directory / 'nonzero-passed'; directory.mkdir()
        process_owner = mock.Mock(environment={'COH_WINE_SESSION': 'private-token'}, receipt={'complete': True})
        self.owner.ctx.run.return_value = {'exit_code': 0}; self.owner.ctx.secrets = []
        child = SimpleNamespace(reader=mock.Mock(), writer=mock.Mock(), process=mock.Mock(),
            output=bytearray(marker(gpu.WGL_PREFIX, wgl_result()).encode()), overflow=False,
            completion={'output_capture_open': True}, text=lambda: marker(gpu.WGL_PREFIX, wgl_result()))
        child.process.poll.return_value = 10
        child.reader.is_alive.return_value = False; child.writer.is_alive.return_value = False
        receipt = {'probe_cleanup_safe': True}
        with (mock.patch.object(device, 'DeviceWineProcessOwner', return_value=process_owner),
                mock.patch.object(gpu, 'run_probe', return_value=child),
                self.assertRaisesRegex(gpu.GPUProfileError, 'exited without success: 10')):
            gpu.private_wgl_probe(self.owner, self.baseline, directory / 'probe.exe', directory, receipt)
        self.assertIs(receipt['probe_cleanup_safe'], True)
        self.assertFalse((directory / 'wineprefix').exists())

    def test_final_probe_owner_failure_marks_parent_cleanup_unsafe(self):
        owner = mock.Mock(); owner.args.wineserver = Path('/wine/wineserver')
        receipt = {'probe_cleanup_safe': False}
        process_owner = mock.Mock(receipt={'complete': False})
        process_owner.cleanup.side_effect = gpu.GPUProfileError('survivor')
        owner.gpu_probe_owners = [(process_owner, {'WINEPREFIX': '/probe-only'}, None, receipt)]
        self.assertTrue(gpu.cleanup_probes(owner)); self.assertIs(receipt['probe_cleanup_safe'], False)



class PriorPrefixShutdownTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.prefix = self.root / 'prefix'; self.prefix.mkdir(mode=0o700)
        self.server_base = self.root / 'wine-tmp'
        info = self.prefix.stat()
        self.server = self.server_base / ('server-%x-%x' % (info.st_dev, info.st_ino))

    def test_absent_native_namespace_is_read_only(self):
        receipt = gpu.absent_wine_endpoint(self.prefix, server_base=self.server_base)
        self.assertEqual([None, None], receipt['server_directories'])
        self.assertFalse(self.server_base.exists())

    def test_native_endpoint_uses_guest_uid_while_owner_census_uses_real_uid(self):
        original = Path.lstat
        observed = []
        def lookup(path):
            if str(path).startswith('/tmp/.wine-712345'):
                observed.append(str(path))
                raise FileNotFoundError(str(path))
            return original(path)
        with mock.patch.object(gpu.os, 'getuid', return_value=712345), \
                mock.patch.object(Path, 'lstat', lookup):
            receipt = gpu.absent_wine_endpoint(self.prefix)
        self.assertEqual([None, None], receipt['server_directories'])
        self.assertEqual('/tmp/.wine-712345', observed[0])
        self.assertTrue(any(path.startswith('/tmp/.wine-712345/server-') for path in observed))

    def test_existing_lock_socket_symlink_or_unowned_directory_rejected(self):
        self.server_base.mkdir(mode=0o700); self.server.mkdir(mode=0o700)
        for name in ('lock', 'socket'):
            path = self.server / name
            path.write_bytes(b'')
            with self.subTest(name=name), self.assertRaises(gpu.GPUProfileError):
                gpu.absent_wine_endpoint(self.prefix, server_base=self.server_base)
            path.unlink()
            path.symlink_to(self.root / 'missing-target')
            with self.subTest(link=name), self.assertRaises(gpu.GPUProfileError):
                gpu.absent_wine_endpoint(self.prefix, server_base=self.server_base)
            path.unlink()
        self.server.chmod(0o777)
        with self.assertRaises(gpu.GPUProfileError):
            gpu.absent_wine_endpoint(self.prefix, server_base=self.server_base)

    def test_real_prior_process_owner_is_detected_and_never_signaled(self):
        environment = dict(os.environ, WINEPREFIX=str(self.prefix))
        child = subprocess.Popen([sys.executable, '-u', '-c',
            'import sys; from pathlib import Path; print(Path("/proc/self/stat").read_text().split()[0]); sys.stdin.buffer.read()'],
                                 env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        proc_pid = int(child.stdout.readline()); child.stdout.close()
        # Restrict the test census to actual child proc records: hosted Android
        # style PID namespaces can hide unrelated same-UID runner processes.
        proc = self.root / 'proc'; proc.mkdir()
        (proc / 'self').symlink_to('/proc/self')
        (proc / str(proc_pid)).symlink_to('/proc/' + str(proc_pid))
        try:
            with self.assertRaisesRegex(gpu.GPUProfileError, 'live processes or workers'):
                gpu.observe_prior_prefix_owners(self.prefix, mock.Mock(), proc_root=proc)
            self.assertIsNone(child.poll())
        finally:
            child.stdin.close(); child.wait(timeout=5)
        receipt = gpu.observe_prior_prefix_owners(self.prefix, mock.Mock(), proc_root=proc)
        self.assertEqual(0, receipt['matching_processes'])
        self.assertTrue(receipt['complete'])
        self.assertEqual(0, receipt['signals_sent'])

    def test_unreadable_prior_same_uid_owner_is_not_assumed_stopped(self):
        child = subprocess.Popen([sys.executable, '-u', '-c',
            'import sys; from pathlib import Path; print(Path("/proc/self/stat").read_text().split()[0]); sys.stdin.buffer.read()'],
                                 env=dict(os.environ, WINEPREFIX=str(self.prefix)), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        proc_pid = int(child.stdout.readline()); child.stdout.close()
        proc = self.root / 'proc'; proc.mkdir()
        (proc / 'self').symlink_to('/proc/self')
        (proc / str(proc_pid)).symlink_to('/proc/' + str(proc_pid))
        original = device.DeviceWineProcessOwner.has_token
        def unreadable(owner, path):
            if path.name == str(proc_pid):
                raise PermissionError('synthetic inaccessible environment')
            return original(owner, path)
        try:
            with mock.patch.object(device.DeviceWineProcessOwner, 'has_token', unreadable), \
                    self.assertRaisesRegex(gpu.GPUProfileError, 'ownership could not be proved'):
                gpu.observe_prior_prefix_owners(self.prefix, mock.Mock(), proc_root=proc)
            self.assertIsNone(child.poll())
        finally:
            child.stdin.close(); child.wait(timeout=5)

    def fake_process(self, proc, pid, starttime, *, state='S', group=None, token=True):
        path = proc / str(pid) if group is None else proc / str(group) / 'task' / str(pid)
        path.mkdir(parents=True, exist_ok=True)
        (path / 'status').write_text('Uid:\t42 42 42 42\nPid:\t%d\nTgid:\t%d\nNSpid:\t%d\n' %
                                   (pid, pid if group is None else group, pid))
        fields = [state, '1', str(pid if group is None else group), '1'] + ['0'] * 15 + [str(starttime)]
        (path / 'stat').write_text(str(pid) + ' (fixture) ' + ' '.join(fields))
        if token:
            (path / 'environ').write_bytes(b'WINEPREFIX=' + os.fsencode(self.prefix) + b'\0')
        return path

    def process_scope_fixture(self):
        proc = self.root / 'fixture-proc'; proc.mkdir()
        boot = proc / 'sys/kernel/random'; boot.mkdir(parents=True)
        boot_id = '01234567-89ab-cdef-0123-456789abcdef'
        (boot / 'boot_id').write_text(boot_id)
        scope = {'format': 1, 'boot_id': boot_id, 'real_uid': 42, 'earliest_owner_starttime': 20}
        def initialize(observer):
            observer.initialized = True
            observer.real_uid = 42
            observer.excluded = set()
            observer.direct_pid_view = True
            observer.diagnostic_starttime = 100
        return proc, scope, initialize

    def test_scope_excludes_pre_generation_service_but_includes_older_session_owner(self):
        proc, scope, initialize = self.process_scope_fixture()
        self.fake_process(proc, 123, 19, token=False)
        owner = self.fake_process(proc, 124, 50)
        with mock.patch.object(device.DeviceWineProcessOwner, 'initialize', initialize):
            with self.assertRaisesRegex(gpu.GPUProfileError, 'live processes or workers'):
                gpu.observe_prior_prefix_owners(self.prefix, mock.Mock(), prior_owner=scope, proc_root=proc)
            (owner / 'environ').write_bytes(b'WINEPREFIX=/different-prefix\0')
            receipt = gpu.observe_prior_prefix_owners(self.prefix, mock.Mock(), prior_owner=scope, proc_root=proc)
        self.assertTrue(receipt['complete'])
        self.assertEqual(20, receipt['earliest_owner_starttime'])
        self.assertEqual(0, receipt['signals_sent'])

    def test_dead_prior_leader_with_live_worker_blocks_reuse(self):
        proc, scope, initialize = self.process_scope_fixture()
        self.fake_process(proc, 124, 50, state='Z', token=False)
        self.fake_process(proc, 125, 51, group=124)
        with mock.patch.object(device.DeviceWineProcessOwner, 'initialize', initialize), \
                self.assertRaisesRegex(gpu.GPUProfileError, 'live processes or workers'):
            gpu.observe_prior_prefix_owners(self.prefix, mock.Mock(), prior_owner=scope, proc_root=proc)

    def test_changed_boot_uid_future_start_or_malformed_scope_requires_cold_prefix(self):
        proc, scope, initialize = self.process_scope_fixture()
        for key, value in [('boot_id', 'fedcba98-7654-3210-fedc-ba9876543210'),
                ('real_uid', 99), ('earliest_owner_starttime', 101), ('earliest_owner_starttime', True),
                ('earliest_owner_starttime', 0), ('format', True)]:
            with self.subTest(key=key, value=value), \
                    mock.patch.object(device.DeviceWineProcessOwner, 'initialize', initialize), \
                    self.assertRaises(gpu.GPUProfileError):
                gpu.observe_prior_prefix_owners(self.prefix, mock.Mock(), prior_owner=dict(scope, **{key: value}),
                                               proc_root=proc)


class ProbePrefixReuseTests(unittest.TestCase):
    """Real cache files and locks; native probe/cleanup results are fixture inputs."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.owner, self.environment = make_owner(self.root)
        self.owner.ctx.secrets = []
        self.owner.ctx.report['asset_sha256']['runtime-lock.json'] = '1' * 64
        self.owner.ctx.report['wine_initialization'] = {'runtime_lock_sha256': '1' * 64}
        self.owner.args.wine.write_bytes(b'fixed Wine executable')
        self.owner.args.wineserver.write_bytes(b'fixed Wine server executable')
        self.owner.ctx.run.return_value = {'exit_code': 0}
        self.attempt = 0
        self.native_stopped = mock.patch.object(base, 'verify_wine_stopped', return_value={
            'prefix_lock_free': True, 'server_socket_inactive': True})
        self.stopped = self.native_stopped.start(); self.addCleanup(self.native_stopped.stop)

    def receipt(self):
        return {'probe_cleanup_safe': True, 'archive_sha256': '2' * 64,
                'manifest_sha256': '3' * 64}

    def cache(self, receipt=None):
        receipt = receipt or self.receipt()
        cache = gpu.ProbePrefixCache(self.owner, self.environment, receipt)
        self.addCleanup(cache.release)
        return cache, receipt

    def run_probe(self, *, complete=True, passed=True, cleanup_error=False):
        self.attempt += 1
        directory = self.owner.root / ('attempt-' + str(self.attempt)); directory.mkdir()
        process_owner = mock.Mock(environment={'COH_WINE_SESSION': 'private-' + str(self.attempt)},
            receipt={'complete': complete, 'remaining': 0 if complete else 1})
        value = wgl_result() if passed else dict(wgl_result(), passed=False, status='failed', failure='fresh_failure')
        output = marker(gpu.WGL_PREFIX, value)
        child = SimpleNamespace(reader=mock.Mock(), writer=mock.Mock(), process=mock.Mock(),
            output=bytearray(output.encode()), overflow=False, completion={'output_capture_open': True},
            text=lambda: output)
        child.process.poll.return_value = 0
        child.reader.is_alive.return_value = False; child.writer.is_alive.return_value = False
        def execute(_owner, _label, _command, environment, *args, **kwargs):
            prefix = Path(environment['WINEPREFIX'])
            (prefix / 'system.reg').write_text('current private registry')
            return child
        receipt = self.receipt()
        with mock.patch.object(device, 'DeviceWineProcessOwner', return_value=process_owner), \
                mock.patch.object(gpu, 'run_probe', side_effect=execute) as execute_probe:
            if not complete or cleanup_error:
                with self.assertRaises(gpu.GPUCleanupError):
                    gpu.private_wgl_probe(self.owner, self.environment, directory/'probe.exe', directory, receipt)
            elif not passed:
                with self.assertRaises(gpu.GPUProfileError):
                    gpu.private_wgl_probe(self.owner, self.environment, directory/'probe.exe', directory, receipt)
            else:
                self.assertEqual(value, gpu.private_wgl_probe(
                    self.owner, self.environment, directory/'probe.exe', directory, receipt))
        self.assertEqual(1, execute_probe.call_count)
        self.assertEqual('/accepted-prefix', self.environment['WINEPREFIX'])
        return receipt, Path(execute_probe.call_args.args[3]['WINEPREFIX'])

    def test_each_reused_initialized_prefix_still_executes_current_wgl_probe(self):
        first, prefix = self.run_probe()
        second, again = self.run_probe()
        self.assertEqual(prefix, again)
        self.assertFalse(first['probe_prefix_cache']['reused'])
        self.assertTrue(second['probe_prefix_cache']['reused'])
        for receipt in (first, second):
            self.assertTrue(receipt['probe_prefix_cache']['published_closed'])
            self.assertFalse(receipt['probe_prefix_cache']['hardware_result_reused'])
            self.assertEqual(wgl_result(), receipt['wine_gl_probe'])
        self.assertEqual(3, self.stopped.call_count)  # each close, plus prior close check
        self.assertTrue(prefix.is_dir())

    def test_three_successive_checkouts_keep_original_generation_owner_age(self):
        initial = {'format': 1, 'boot_id': '01234567-89ab-cdef-0123-456789abcdef',
                   'real_uid': 42, 'earliest_owner_starttime': 100}
        with mock.patch.object(gpu, 'prior_owner_scope', return_value=initial) as capture:
            first, prefix = self.run_probe()
            second, again = self.run_probe()
            third, final = self.run_probe()
        self.assertEqual(prefix, again)
        self.assertEqual(prefix, final)
        self.assertTrue(second['probe_prefix_cache']['reused'])
        self.assertTrue(third['probe_prefix_cache']['reused'])
        self.assertEqual(1, capture.call_count, 'Reuse must not replace the original generation birth')
        marker_path, = self.owner.root.glob('gpu-probe-prefix-*.json')
        self.assertEqual(initial, json.loads(marker_path.read_text())['prior_owner'])
        self.stopped.side_effect = [base.DiagnosticError(
            'Wine server lock missing; cannot prove prefix shutdown'),
            {'prefix_lock_free': True, 'server_socket_inactive': True}]
        with mock.patch.object(gpu, 'absent_wine_endpoint', return_value={}), \
                mock.patch.object(gpu, 'observe_prior_prefix_owners', return_value={}) as census:
            fourth, after_missing_tmp = self.run_probe()
        self.assertEqual(prefix, after_missing_tmp)
        census.assert_called_once_with(prefix, self.owner.ctx, prior_owner=initial)
        self.assertEqual(initial, json.loads(marker_path.read_text())['prior_owner'])

    def test_reused_legacy_generation_does_not_invent_later_owner_age(self):
        first, prefix = self.run_probe()
        with mock.patch.object(gpu, 'prior_owner_scope', side_effect=AssertionError('Old age replaced')):
            second, again = self.run_probe()
        self.assertEqual(prefix, again)
        marker_path, = self.owner.root.glob('gpu-probe-prefix-*.json')
        self.assertIsNone(json.loads(marker_path.read_text())['prior_owner'])

    def test_busy_or_interrupted_prefix_is_preserved_and_never_reused(self):
        first, prefix = self.run_probe(complete=False)
        self.assertFalse(first['probe_prefix_cache']['published_closed'])
        second, fresh = self.run_probe()
        self.assertNotEqual(prefix, fresh)
        self.assertTrue(prefix.is_dir())
        self.assertFalse(second['probe_prefix_cache']['reused'])
        self.assertIn('did not prove closed', second['probe_prefix_cache']['reuse_refused'])

    def test_changed_prefix_retains_old_generation_and_uses_fresh_private_one(self):
        first, prefix = self.run_probe()
        (prefix / 'system.reg').write_text('changed by somebody else')
        second, fresh = self.run_probe()
        self.assertNotEqual(prefix, fresh)
        self.assertEqual('changed by somebody else', (prefix / 'system.reg').read_text())
        self.assertFalse(second['probe_prefix_cache']['reused'])

    def test_live_native_prefix_lock_never_redirects_shutdown_to_old_owner(self):
        first, prefix = self.run_probe()
        self.stopped.side_effect = [base.DiagnosticError('live native owner'),
            {'prefix_lock_free': True, 'server_socket_inactive': True}]
        second, fresh = self.run_probe()
        self.assertNotEqual(prefix, fresh)
        self.assertTrue(prefix.is_dir())
        self.assertIn('not independently stopped', second['probe_prefix_cache']['reuse_refused'])
        self.assertEqual(str(fresh), self.owner.ctx.run.call_args.kwargs['env']['WINEPREFIX'])

    def test_closed_prefix_survives_replaced_guest_tmp_without_reinitialization(self):
        first, prefix = self.run_probe()
        self.stopped.side_effect = [base.DiagnosticError(
            'Wine server lock missing; cannot prove prefix shutdown'),
            {'prefix_lock_free': True, 'server_socket_inactive': True}]
        absent = {'prefix': gpu.ProbePrefixCache.owned_directory(prefix), 'server_directories': [None, None]}
        observation = {'matching_processes': 0, 'complete': True, 'signals_sent': 0}
        with mock.patch.object(gpu, 'absent_wine_endpoint', return_value=absent) as endpoint, \
                mock.patch.object(gpu, 'observe_prior_prefix_owners', return_value=observation) as census:
            second, again = self.run_probe()
        self.assertEqual(prefix, again)
        self.assertTrue(second['probe_prefix_cache']['reused'])
        self.assertTrue(second['probe_prefix_cache']['published_closed'])
        self.assertEqual(2, endpoint.call_count)
        census.assert_called_once_with(prefix, self.owner.ctx, prior_owner=None)
        self.assertEqual(wgl_result(), second['wine_gl_probe'])
        self.assertFalse(second['probe_prefix_cache']['hardware_result_reused'])

    def test_missing_native_lock_requires_current_complete_no_owner_census(self):
        first, prefix = self.run_probe()
        self.stopped.side_effect = [base.DiagnosticError(
            'Wine server lock missing; cannot prove prefix shutdown'),
            {'prefix_lock_free': True, 'server_socket_inactive': True}]
        with mock.patch.object(gpu, 'absent_wine_endpoint', return_value={}), \
                mock.patch.object(gpu, 'observe_prior_prefix_owners', side_effect=gpu.GPUProfileError('live owner')):
            second, fresh = self.run_probe()
        self.assertNotEqual(prefix, fresh)
        self.assertTrue(prefix.is_dir())
        self.assertFalse(second['probe_prefix_cache']['reused'])
        self.assertEqual(str(fresh), self.owner.ctx.run.call_args.kwargs['env']['WINEPREFIX'])

    def test_absent_endpoint_change_during_census_preserves_old_prefix(self):
        first, prefix = self.run_probe()
        self.stopped.side_effect = [base.DiagnosticError(
            'Wine server lock missing; cannot prove prefix shutdown'),
            {'prefix_lock_free': True, 'server_socket_inactive': True}]
        with mock.patch.object(gpu, 'absent_wine_endpoint', side_effect=[{'inode': 1}, {'inode': 2}]), \
                mock.patch.object(gpu, 'observe_prior_prefix_owners', return_value={}):
            second, fresh = self.run_probe()
        self.assertNotEqual(prefix, fresh)
        self.assertTrue(prefix.is_dir())
        self.assertIn('endpoint changed', second['probe_prefix_cache']['reuse_refused'])

    def test_closed_inventory_change_during_census_is_refused(self):
        first, prefix = self.run_probe()
        self.stopped.side_effect = [base.DiagnosticError(
            'Wine server lock missing; cannot prove prefix shutdown'),
            {'prefix_lock_free': True, 'server_socket_inactive': True}]
        def mutate(*args, **kwargs):
            (prefix / 'system.reg').write_text('another writer')
            return {}
        with mock.patch.object(gpu, 'absent_wine_endpoint', return_value={}), \
                mock.patch.object(gpu, 'observe_prior_prefix_owners', side_effect=mutate):
            second, fresh = self.run_probe()
        self.assertNotEqual(prefix, fresh)
        self.assertEqual('another writer', (prefix / 'system.reg').read_text())
        self.assertIn('changed during shutdown', second['probe_prefix_cache']['reuse_refused'])

    def test_missing_native_lock_never_publishes_current_generation(self):
        self.stopped.side_effect = base.DiagnosticError('Wine server lock missing; cannot prove prefix shutdown')
        with mock.patch.object(gpu, 'observe_prior_prefix_owners') as census:
            receipt, prefix = self.run_probe(cleanup_error=True)
        census.assert_not_called()
        self.assertFalse(receipt['probe_prefix_cache']['published_closed'])
        self.assertTrue(prefix.is_dir())

    def test_exclusive_cache_lock_falls_back_without_modifying_locked_generation(self):
        cache, first = self.cache()
        prefix = cache.checkout(self.environment, first)
        before = cache.marker.read_bytes()
        contender, second = self.cache()
        self.assertIsNone(contender.checkout(self.environment, second))
        self.assertEqual(before, cache.marker.read_bytes())
        self.assertTrue(prefix.is_dir())
        self.assertIsNone(contender.fd)

    def test_runtime_or_gpu_identity_change_starts_a_separate_generation(self):
        first, prefix = self.run_probe()
        self.owner.args.wine.write_bytes(b'changed Wine executable')
        second, fresh = self.run_probe()
        self.assertNotEqual(prefix, fresh)
        self.assertFalse(second['probe_prefix_cache']['reused'])
        self.assertTrue(prefix.is_dir())
        cache, receipt = self.cache()
        receipt['archive_sha256'] = '4' * 64
        another = cache.checkout(self.environment, receipt)
        self.assertNotEqual(another, fresh)
        self.assertFalse(receipt['probe_prefix_cache']['reused'])

    def test_invalid_receipt_and_linked_generation_are_preserved(self):
        first, prefix = self.run_probe()
        marker_path = next(self.owner.root.glob('gpu-probe-prefix-*.json'))
        original = marker_path.read_bytes()
        marker_path.write_bytes(b'{invalid')
        cache, receipt = self.cache()
        self.assertIsNone(cache.checkout(self.environment, receipt))
        self.assertEqual(b'{invalid', marker_path.read_bytes())
        marker_path.write_bytes(original)
        moved = prefix.with_name('outside'); prefix.rename(moved); prefix.symlink_to(moved, target_is_directory=True)
        cache2, receipt2 = self.cache()
        fresh = cache2.checkout(self.environment, receipt2)
        self.assertNotEqual(prefix, fresh)
        self.assertTrue(prefix.is_symlink())
        self.assertEqual('current private registry', (moved / 'system.reg').read_text())

    def test_current_wgl_failure_cannot_publish_old_cached_hardware_success(self):
        first, prefix = self.run_probe()
        second, same = self.run_probe(passed=False)
        self.assertEqual(prefix, same)
        self.assertTrue(second['probe_prefix_cache']['reused'])
        self.assertFalse(second['probe_prefix_cache']['published_closed'])
        self.assertFalse(second['wine_gl_probe']['passed'])
        marker_path = next(self.owner.root.glob('gpu-probe-prefix-*.json'))
        self.assertEqual('busy', json.loads(marker_path.read_bytes())['state'])

    def test_symlink_entries_are_recorded_but_never_traversed_and_limit_falls_back(self):
        cache, receipt = self.cache()
        prefix = cache.checkout(self.environment, receipt)
        outside = self.root / 'outside'; outside.mkdir(); (outside / 'keep').write_text('player data')
        (prefix / 'z:').symlink_to(outside, target_is_directory=True)
        inventory = cache.inventory(prefix)
        self.assertEqual(1, inventory['entries'])
        with mock.patch.object(cache, 'LIMIT', 0), self.assertRaisesRegex(gpu.GPUProfileError, 'bound'):
            cache.inventory(prefix)
        self.assertEqual('player data', (outside / 'keep').read_text())

    def test_cancellation_during_reuse_releases_lock_without_republishing_marker(self):
        self.run_probe()
        marker_path = next(self.owner.root.glob('gpu-probe-prefix-*.json'))
        before = marker_path.read_bytes()
        cache, receipt = self.cache()
        self.owner.ctx.check.side_effect = base.Cancelled('Stop requested')
        with self.assertRaises(base.Cancelled):
            cache.checkout(self.environment, receipt)
        self.assertIsNone(cache.fd)
        self.assertEqual(before, marker_path.read_bytes())
        self.owner.ctx.check.side_effect = None
        other, other_receipt = self.cache()
        self.assertIsNotNone(other.checkout(self.environment, other_receipt))
        self.assertTrue(other_receipt['probe_prefix_cache']['reused'])

    def test_directory_inventory_mutation_cannot_publish_a_closed_generation(self):
        cache, receipt = self.cache()
        prefix = cache.checkout(self.environment, receipt)
        import os
        original = os.scandir
        def scan(path):
            result = original(path)
            if Path(path) == prefix:
                (prefix / 'concurrent-file').write_text('changed')
            return result
        with mock.patch.object(os, 'scandir', scan), \
                self.assertRaisesRegex(gpu.GPUProfileError, 'parent changed'):
            cache.close()
        self.assertEqual('busy', json.loads(cache.marker.read_bytes())['state'])
        self.assertFalse(receipt['probe_prefix_cache']['published_closed'])

    def test_replacement_after_checkout_never_launches_or_shuts_down_unknown_prefix(self):
        self.run_probe()
        directory = self.owner.root / 'next-attempt'; directory.mkdir()
        external = self.root / 'external'; external.mkdir(); (external / 'keep').write_text('player data')
        original = gpu.ProbePrefixCache.checkout
        caches = []
        def replaced(cache, *args):
            prefix = original(cache, *args)
            caches.append(cache)
            prefix.rename(prefix.with_name('original-prefix'))
            prefix.symlink_to(external, target_is_directory=True)
            return prefix
        self.owner.ctx.run.reset_mock()
        owner = mock.Mock(environment={'COH_WINE_SESSION': 'new-private'}, receipt={'complete': True})
        with mock.patch.object(gpu.ProbePrefixCache, 'checkout', replaced), \
                mock.patch.object(device, 'DeviceWineProcessOwner', return_value=owner), \
                mock.patch.object(gpu, 'run_probe', side_effect=AssertionError('unowned native launch')) as native, \
                self.assertRaises(gpu.GPUProfileError):
            gpu.private_wgl_probe(self.owner, self.environment, directory/'probe.exe', directory, self.receipt())
        native.assert_not_called(); self.owner.ctx.run.assert_not_called()
        self.assertIsNone(caches[0].fd)
        self.assertEqual('player data', (external / 'keep').read_text())

    def test_root_replacement_after_checkout_releases_lock_before_native_setup(self):
        self.run_probe()
        directory = self.owner.root / 'next-attempt'; directory.mkdir()
        original = gpu.ProbePrefixCache.checkout
        caches = []
        def replaced(cache, *args):
            prefix = original(cache, *args)
            caches.append(cache)
            self.owner.root.rename(self.root / 'original-diagnostic')
            self.owner.root.mkdir(); (self.owner.root / 'keep').write_text('unrelated data')
            return prefix
        self.owner.ctx.run.reset_mock()
        owner = mock.Mock(environment={'COH_WINE_SESSION': 'new-private'}, receipt={'complete': True})
        with mock.patch.object(gpu.ProbePrefixCache, 'checkout', replaced), \
                mock.patch.object(device, 'DeviceWineProcessOwner', return_value=owner), \
                mock.patch.object(gpu, 'run_probe', side_effect=AssertionError('unowned native launch')) as native, \
                self.assertRaises(gpu.GPUProfileError):
            gpu.private_wgl_probe(self.owner, self.environment, directory/'probe.exe', directory, self.receipt())
        native.assert_not_called(); self.owner.ctx.run.assert_not_called()
        self.assertIsNone(caches[0].fd)
        self.assertEqual('unrelated data', (self.owner.root / 'keep').read_text())

    def test_replacement_during_close_inventory_is_preserved_without_safe_cleanup_claim(self):
        original = gpu.ProbePrefixCache.inventory
        external = self.root / 'external'; external.mkdir()
        (external / 'keep').write_text('player data')
        caches = []
        def replaced(cache, prefix):
            caches.append(cache)
            prefix.rename(prefix.with_name('original-prefix'))
            prefix.symlink_to(external, target_is_directory=True)
            return original(cache, prefix)
        with mock.patch.object(gpu.ProbePrefixCache, 'inventory', replaced):
            receipt, prefix = self.run_probe(cleanup_error=True)
        self.assertFalse(receipt['probe_cleanup_safe'])
        self.assertIn('publication_refused', receipt['probe_prefix_cache'])
        self.assertFalse(receipt['probe_prefix_cache']['published_closed'])
        self.assertEqual('busy', json.loads(caches[0].marker.read_bytes())['state'])
        self.assertIsNone(caches[0].fd)
        self.assertTrue(prefix.is_symlink())
        self.assertEqual('player data', (external / 'keep').read_text())

    def test_root_replacement_during_close_preserves_unknown_directory(self):
        original = gpu.ProbePrefixCache.inventory
        caches = []
        def replaced(cache, prefix):
            caches.append(cache)
            self.owner.root.rename(self.root / 'original-diagnostic')
            self.owner.root.mkdir(); (self.owner.root / 'keep').write_text('unrelated data')
            return original(cache, prefix)
        with mock.patch.object(gpu.ProbePrefixCache, 'inventory', replaced):
            receipt, _ = self.run_probe(cleanup_error=True)
        self.assertFalse(receipt['probe_cleanup_safe'])
        self.assertIn('publication_refused', receipt['probe_prefix_cache'])
        self.assertFalse(receipt['probe_prefix_cache']['published_closed'])
        self.assertIsNone(caches[0].fd)
        self.assertEqual('unrelated data', (self.owner.root / 'keep').read_text())
        marker_path = next((self.root / 'original-diagnostic').glob('gpu-probe-prefix-*.json'))
        self.assertEqual('busy', json.loads(marker_path.read_bytes())['state'])

    def test_prefix_replacement_after_inventory_cannot_publish_closed_generation(self):
        original = gpu.ProbePrefixCache.inventory
        def replaced(cache, prefix):
            inventory = original(cache, prefix)
            prefix.rename(prefix.with_name('original-prefix'))
            prefix.mkdir(); (prefix / 'keep').write_text('unrelated data')
            return inventory
        with mock.patch.object(gpu.ProbePrefixCache, 'inventory', replaced):
            receipt, prefix = self.run_probe(cleanup_error=True)
        self.assertFalse(receipt['probe_cleanup_safe'])
        self.assertFalse(receipt['probe_prefix_cache']['published_closed'])
        self.assertEqual('unrelated data', (prefix / 'keep').read_text())

    def test_optional_cache_publication_io_failure_preserves_proved_stopped_prefix(self):
        original = gpu.ProbePrefixCache.publish
        caches = []
        def publish(cache, value):
            caches.append(cache)
            if value['state'] == 'closed':
                raise OSError('filesystem full')
            return original(cache, value)
        with mock.patch.object(gpu.ProbePrefixCache, 'publish', publish):
            receipt, prefix = self.run_probe()
        self.assertTrue(receipt['probe_cleanup_safe'])
        self.assertTrue(receipt['probe_prefix_cache']['preserved_after_publication_error'])
        self.assertFalse(receipt['probe_prefix_cache']['published_closed'])
        self.assertEqual('busy', json.loads(caches[-1].marker.read_bytes())['state'])
        self.assertIsNone(caches[-1].fd)
        self.assertTrue(prefix.is_dir())
        self.assertEqual(2, self.stopped.call_count)

def os_environment():
    import os
    return os.environ.copy()


def actual_method(text, signature):
    start = text.index(signature); cursor = text.index('{', start); depth = 1; end = cursor + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}'); end += 1
    return text[start:end]


class AndroidSelectionTests(unittest.TestCase):
    def test_actual_selection_preferences_snapshot_and_receipt_gate_execute(self):
        source = (JAVA / 'ClientRuntime.java').read_text()
        methods = '\n'.join(actual_method(source, signature) for signature in
            ('public static String gpuProfileEnabled(', 'public static synchronized void setGpuProfileEnabled(',
             'private boolean gpuProfileReportMatches('))
        harness = r'''
import java.util.*;
public final class GPUProfileHost {
 static final class JSONObject extends HashMap<String,Object> {
  JSONObject putValue(String k,Object v){put(k,v);return this;}
  Object opt(String k){return get(k);} boolean isNull(String k){return !containsKey(k)||get(k)==null;}
  String optString(String k){Object v=get(k);return v instanceof String?(String)v:"";}
  String getString(String k){return (String)get(k);}
  JSONObject optJSONObject(String k){Object v=get(k);return v instanceof JSONObject?(JSONObject)v:null;}
  JSONObject getJSONObject(String k){return (JSONObject)get(k);}
 }
 static final class Context {
  static final int MODE_PRIVATE=0; String value; Context getSharedPreferences(String p,int mode){return this;}
  String getString(String key,String fallback){return value==null?fallback:value;}
  Context edit(){return this;} Context putString(String key,String v){value=v;return this;} void apply(){}
 }
 static boolean active; static boolean operationInProgress(){return active;}
 String session="owned",gpuProfileRequested="software"; JSONObject manifest=new JSONObject();
 boolean gpuCheckMemoryRequested=true;
 ACTUAL_METHODS
 static void require(boolean ok){if(!ok)throw new AssertionError();}
 static JSONObject receipt(String requested,String selected,String state){
  JSONObject r=new JSONObject().putValue("format",1).putValue("session_id","owned")
   .putValue("requested",requested).putValue("selected",selected).putValue("state",state)
   .putValue("launch_label","actual-coh-client").putValue("probe_cleanup_safe",true);
  for(String f:new String[]{"shared_wine_environment_modified","game_prefix_modified_by_probe",
   "game_rendering_validated","hardware_acceleration_validated","physical_fps_improvement_validated",
   "automatic_mid_game_fallback"})r.putValue(f,false);return r;
 }
 public static void main(String[] args)throws Exception {
  Context c=new Context();require(gpuProfileEnabled(c).equals("software"));c.value="hostile";
  require(gpuProfileEnabled(c).equals("software"));setGpuProfileEnabled(c,"turnip");require(c.value.equals("turnip"));
  active=true;setGpuProfileEnabled(c,"software");require(c.value.equals("turnip"));active=false;
  try{setGpuProfileEnabled(c,"hostile");throw new AssertionError();}catch(IllegalArgumentException expected){}
  GPUProfileHost owner=new GPUProfileHost();
  JSONObject r=receipt("software","software","software_default"),report=new JSONObject().putValue("client_gpu_profile",r);
  require(owner.gpuProfileReportMatches(report));r.putValue("format",true);require(!owner.gpuProfileReportMatches(report));r.putValue("format",1);
  r.putValue("requested","turnip");require(!owner.gpuProfileReportMatches(report));owner.gpuProfileRequested="turnip";
  r=receipt("turnip","software","software_fallback").putValue("fallback_reason","No KGSL");report.putValue("client_gpu_profile",r);
  require(owner.gpuProfileReportMatches(report));r.putValue("probe_cleanup_safe",false);require(!owner.gpuProfileReportMatches(report));
  r=receipt("turnip","turnip","selected_after_probes").putValue("archive_sha256","pin")
   .putValue("vulkan_probe",new JSONObject().putValue("status","passed"))
   .putValue("wine_gl_probe",new JSONObject().putValue("status","passed").putValue("passed",true));
  owner.manifest.putValue("files",new JSONObject().putValue("hardware-renderer.zip",new JSONObject().putValue("sha256","pin")));
  report.putValue("client_gpu_profile",r);require(owner.gpuProfileReportMatches(report));
  r.putValue("archive_sha256","other");require(!owner.gpuProfileReportMatches(report));r.putValue("archive_sha256","pin");
  r.putValue("session_id","foreign");require(!owner.gpuProfileReportMatches(report));
  // 14.0.18: the Wine GL result of the launch before counts only under its own state, marked as
  // remembered, and with the option on; a fresh result may not be marked.
  r.putValue("session_id","owned");require(owner.gpuProfileReportMatches(report));
  r.putValue("state","selected_after_remembered_probes");require(!owner.gpuProfileReportMatches(report));
  r.getJSONObject("wine_gl_probe").putValue("remembered",true);require(owner.gpuProfileReportMatches(report));
  owner.gpuCheckMemoryRequested=false;require(!owner.gpuProfileReportMatches(report));owner.gpuCheckMemoryRequested=true;
  r.putValue("state","selected_after_probes");require(!owner.gpuProfileReportMatches(report));
  r.getJSONObject("wine_gl_probe").putValue("remembered",false);require(owner.gpuProfileReportMatches(report));
  System.out.println("GPU actual Android selection and receipt gates passed");
 }
}'''.replace('ACTUAL_METHODS', methods)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary); file = directory / 'GPUProfileHost.java'; file.write_text(harness)
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8',
                            '-d', str(directory), str(file)], check=True, capture_output=True, text=True)
            result = subprocess.run(['java', '-cp', str(directory), 'GPUProfileHost'], check=True, capture_output=True, text=True)
        self.assertIn('GPU actual Android selection and receipt gates passed', result.stdout)
        body = actual_method(source, 'private Result runCharacter(')
        self.assertEqual(body.count('gpuProfileRequested=gpuProfileEnabled(context);'), 1)
        self.assertIn('"COH_CLIENT_GPU_PROFILE="+gpuProfileRequested', body)

    def test_sidebar_selection_is_disabled_during_owned_operation_and_uses_fixed_labels(self):
        source = (JAVA / 'ClientActivity.java').read_text()
        self.assertIn('new String[]{"Software (current)","GPU test"}', source)
        self.assertIn('gpuProfile.setEnabled(idle)', source)
        self.assertIn('position==1?"turnip":"software"', source)


if __name__ == '__main__': unittest.main()
