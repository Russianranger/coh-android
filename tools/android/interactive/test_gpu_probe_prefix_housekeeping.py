"""14.0.20: GPU probe prefixes that no receipt names are removed.

Thor, 2026-12-15 to 2026-12-22: every launch read "GPU prefix retained generation bound
reached". Each refused reuse had made a new 0.97 GB prefix and kept the old one, checkout
allows eight, and nothing removed any. Real cache files, receipts and locks; the process
census and the native probe are fixture inputs, as in test_client_gpu_profile.
"""
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'android/guest'), str(ROOT / 'tools/android/interactive')]
import client_gpu_profile as gpu
import diagnostic as base
import test_client_gpu_profile as fixtures

KEY, OTHER = 'a' * 24, 'b' * 24
OLD = 7 * 24 * 3600


def generation(root, key, number, *, age=OLD):
    path = root / ('gpu-probe-prefix-%s-%032x' % (key, number))
    path.mkdir(mode=0o700)
    (path / 'system.reg').write_text('registry of generation %d' % number)
    (path / 'dosdevices').mkdir()
    os.symlink('/', path / 'dosdevices' / 'z:')
    stamp = time.time() - age
    for leaf in (path / 'system.reg', path):
        os.utime(leaf, (stamp, stamp), follow_symlinks=False)
    return path


def receipt(root, key, prefix, state='closed'):
    path = root / ('gpu-probe-prefix-' + key + '.json')
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        json.dump({'format': 1, 'policy': gpu.ProbePrefixCache.POLICY, 'identity': {}, 'prefix': prefix.name,
                   'state': state}, stream)
    return path


class Housekeeping(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.owner, _ = fixtures.make_owner(Path(self.temp.name))
        self.root = self.owner.root
        self.no_users = mock.Mock(return_value={'matching_processes': 0, 'complete': True})
        # A folder's own ctime is "now" in a test; the age rule reads the newer of mtime and ctime.
        self.later = time.time() + gpu.PRUNE_MIN_AGE_SECONDS + 60

    def prune(self, **arguments):
        arguments.setdefault('census', self.no_users)
        arguments.setdefault('now', self.later)
        return gpu.prune_probe_prefixes(self.owner, **arguments)

    def test_generations_no_receipt_names_go_and_the_named_one_stays(self):
        named = generation(self.root, KEY, 1)
        marker = receipt(self.root, KEY, named)
        before = marker.read_bytes()
        orphans = [generation(self.root, KEY, number) for number in range(2, 9)]
        other_named = generation(self.root, OTHER, 20)
        receipt(self.root, OTHER, other_named, state='busy')
        other_orphan = generation(self.root, OTHER, 21)
        record = self.prune()
        self.assertEqual((record['generations'], record['named'], record['removed'], record['skipped']), (10, 2, 8, None))
        self.assertTrue(named.is_dir() and other_named.is_dir())          # a receipt names them, closed or busy
        self.assertFalse(any(path.exists() for path in orphans + [other_orphan]))
        self.assertEqual(marker.read_bytes(), before)
        self.assertEqual({proof for _, proof in record['removed_names']}, {'no_process_has_this_prefix'})
        self.assertEqual(self.no_users.call_count, 8)
        self.assertTrue(Path('/').is_dir())                               # the link named z: went, not its target
        self.assertEqual(self.prune()['removed'], 0)                      # and nothing is left to do

    def test_a_folder_changed_a_moment_ago_stays(self):
        fresh = generation(self.root, KEY, 1, age=5)
        record = self.prune(now=time.time())
        self.assertTrue(fresh.is_dir())
        self.assertEqual(record['kept'], [[fresh.name[-12:], 'changed_a_moment_ago']])
        self.no_users.assert_not_called()

    def test_a_receipt_that_cannot_be_read_keeps_everything(self):
        orphan = generation(self.root, KEY, 2)
        for content, mode in ((b'not json', 0o600), (b'{"format":1,"policy":"other","prefix":"x"}', 0o600),
                              (json.dumps({'format': 1, 'policy': gpu.ProbePrefixCache.POLICY,
                                           'prefix': orphan.name}).encode(), 0o644)):
            with self.subTest(content=content[:20], mode=mode):
                path = self.root / ('gpu-probe-prefix-' + KEY + '.json')
                path.write_bytes(content); path.chmod(mode)
                record = self.prune()
                self.assertTrue(orphan.is_dir())
                self.assertEqual(record['removed'], 0)
                self.assertTrue(record['skipped'].startswith('receipt_not_readable'))

    def test_without_a_complete_census_only_a_folder_untouched_since_before_this_boot_goes(self):
        proc = Path(self.temp.name) / 'proc'; proc.mkdir()
        (proc / 'uptime').write_text('3600.00 1000.00\n')                 # this boot began an hour ago
        old = generation(self.root, KEY, 2)                               # last written a week ago
        used = generation(self.root, KEY, 3)
        week_ago, in_this_boot = self.later - OLD, self.later - 1800
        dated = {old: week_ago, old / 'system.reg': week_ago, used: week_ago, used / 'system.reg': in_this_boot}
        refused = mock.Mock(side_effect=gpu.GPUProfileError('Prior GPU prefix ownership could not be proved: '
                                                            'Prior GPU probe prefix ownership inspection is incomplete'))
        with mock.patch.object(Path, 'lstat', self.dated_lstat(dated)):
            record = self.prune(census=refused, proc_root=proc)
        self.assertFalse(old.exists())
        self.assertTrue(used.is_dir())                                    # its registry was written in this boot
        self.assertEqual(record['removed_names'], [[old.name[-12:], 'unchanged_since_before_this_boot']])
        self.assertEqual(record['kept'][0][0], used.name[-12:])
        self.assertTrue(record['kept'][0][1].startswith('in_use_not_ruled_out'))
        # No uptime to read: nothing is certain, so nothing goes.
        third = generation(self.root, KEY, 4)
        with mock.patch.object(Path, 'lstat', self.dated_lstat({third: week_ago, third / 'system.reg': week_ago})):
            record = self.prune(census=refused, proc_root=Path(self.temp.name) / 'absent')
        self.assertTrue(third.is_dir())
        self.assertEqual(record['removed'], 0)

    def dated_lstat(self, changed):
        """lstat with the given entries' times set (a test cannot set a change time)."""
        original = Path.lstat
        def lookup(path, *arguments, **keywords):
            info = original(path, *arguments, **keywords)
            if Path(path) in changed:
                return os.stat_result(list(info)[:7] + [int(changed[Path(path)])] * 3)
            return info
        return lookup

    def test_an_endpoint_a_running_checkout_or_a_foreign_entry_keeps_the_folder(self):
        orphan = generation(self.root, KEY, 2)
        with mock.patch.object(gpu, 'absent_wine_endpoint',
                               side_effect=gpu.GPUProfileError('Prior GPU Wine lock or endpoint exists without shutdown proof')):
            record = self.prune()
        self.assertTrue(orphan.is_dir())
        self.assertIn('endpoint exists', record['kept'][0][1])
        lock = self.root / ('gpu-probe-prefix-' + KEY + '.lock')
        descriptor = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, descriptor)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)            # a checkout of this key is in its probe
        record = self.prune()
        self.assertTrue(orphan.is_dir())
        self.assertEqual(record['kept'], [[orphan.name[-12:], 'a_checkout_of_its_key_is_running']])
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        target = Path(self.temp.name) / 'elsewhere'; target.mkdir()
        (target / 'kept.txt').write_text('not ours to remove')
        link = self.root / ('gpu-probe-prefix-%s-%032x' % (OTHER, 9))
        os.symlink(target, link)
        record = self.prune()
        self.assertFalse(orphan.exists())                                  # the lock is free again
        self.assertTrue(link.is_symlink() and (target / 'kept.txt').is_file())
        self.assertIn([link.name[-12:], 'not_an_owned_folder'], record['kept'])

    def test_a_live_process_found_by_the_census_keeps_the_folder_even_when_it_is_old(self):
        proc = Path(self.temp.name) / 'proc'; proc.mkdir()
        (proc / 'uptime').write_text('3600.00 1000.00\n')
        orphan = generation(self.root, KEY, 2)
        week_ago = self.later - OLD
        found = mock.Mock(side_effect=gpu.GPUProfileError(
            'Prior GPU prefix ownership could not be proved: Prior GPU probe prefix still has live processes or workers'))
        with mock.patch.object(Path, 'lstat', self.dated_lstat({orphan: week_ago, orphan / 'system.reg': week_ago})):
            record = self.prune(census=found, proc_root=proc)
        # Untouched since before this boot, and still not removed: the census found a user, it did not merely fail.
        self.assertTrue(orphan.is_dir())
        self.assertEqual(record['kept'], [[orphan.name[-12:], 'a_process_has_this_prefix']])

    def test_the_time_of_one_launch_is_bounded_and_a_cancelled_session_stops_it(self):
        orphans = [generation(self.root, KEY, number) for number in range(2, 6)]
        record = self.prune(budget=0.0)
        self.assertEqual(record['removed'], 0)
        self.assertEqual({reason for _, reason in record['kept']}, {'left_for_the_next_launch'})
        self.owner.ctx.check.side_effect = base.Cancelled('stop')
        with self.assertRaises(base.Cancelled):
            self.prune()
        self.assertTrue(all(path.is_dir() for path in orphans))

    def test_a_removal_is_cut_off_at_the_launchs_time_and_the_next_launch_goes_on(self):
        # A Wine prefix holds thousands of files and a lookup costs about a millisecond through PRoot.
        orphan = generation(self.root, KEY, 2)
        for folder in range(6):
            (orphan / 'drive_c' / ('dir%d' % folder)).mkdir(parents=True)
            for leaf in range(20):
                (orphan / 'drive_c' / ('dir%d' % folder) / ('file%d.dll' % leaf)).write_bytes(b'x')
        total = sum(1 for _ in orphan.rglob('*'))
        ticks = {'now': 100.0}
        real = gpu.time.monotonic
        def clock():
            ticks['now'] += 0.01                                      # every look at the clock is 10 ms later
            return ticks['now']
        with mock.patch.object(gpu.time, 'monotonic', clock):
            first = self.prune(budget=0.5)
        left = sum(1 for _ in orphan.rglob('*'))
        self.assertTrue(orphan.is_dir() and 0 < left < total)
        self.assertEqual((first['removed'], first['partly_removed']), (0, 1))
        self.assertEqual(first['kept'], [[orphan.name[-12:], 'partly_removed_the_rest_at_the_next_launch']])
        self.assertTrue((orphan / gpu.PRUNE_MARKER).is_file())           # the folder says its removal has begun
        self.assertEqual(self.no_users.call_count, 1)
        # The next launch: the folder was changed a moment ago (by the removal itself) and still goes on,
        # without asking again who uses it.
        second = self.prune(now=time.time())
        self.assertFalse(orphan.exists())
        self.assertEqual(second['removed_names'], [[orphan.name[-12:], 'removal_begun_at_an_earlier_launch']])
        self.assertEqual(self.no_users.call_count, 1)
        # A removal that was cut off is finished before another one is begun (else eight folders could
        # each be partly removed and the cache still be full).
        old_one, cut_off = generation(self.root, KEY, 4), generation(self.root, KEY, 5)
        (cut_off / gpu.PRUNE_MARKER).write_text('')
        calls = []
        real_remove = gpu.remove_tree_until
        def remove(path, deadline, check=None):
            calls.append(Path(path).name)
            return real_remove(path, deadline, check)
        week_ago = time.time() - 7 * 86400
        with mock.patch.object(gpu, 'remove_tree_until', remove), \
                mock.patch.object(Path, 'lstat', self.dated_lstat({old_one: week_ago})):
            third = self.prune(now=time.time())
        self.assertEqual(calls, [cut_off.name, old_one.name])
        self.assertEqual(third['removed'], 2)
        # A begun removal still stops for a Wine endpoint, and a folder a receipt names is never begun.
        other = generation(self.root, KEY, 3); (other / gpu.PRUNE_MARKER).write_text('x')
        with mock.patch.object(gpu, 'absent_wine_endpoint', side_effect=gpu.GPUProfileError('endpoint exists')):
            self.assertEqual(self.prune(now=time.time())['removed'], 0)
        receipt(self.root, KEY, other)
        self.assertEqual(self.prune(now=time.time())['generations'], 1)
        self.assertTrue(other.is_dir())

    def test_the_removal_never_goes_through_a_link(self):
        outside = Path(self.temp.name) / 'outside'; (outside / 'deep').mkdir(parents=True)
        (outside / 'deep' / 'kept.txt').write_text('kept')
        orphan = generation(self.root, KEY, 2)
        os.symlink(outside, orphan / 'drive_c_link')
        os.symlink(outside / 'deep' / 'kept.txt', orphan / 'file_link')
        (orphan / 'sub').mkdir(); os.symlink(outside, orphan / 'sub' / 'again')
        self.assertTrue(gpu.remove_tree_until(orphan, time.monotonic() + 30))
        self.assertFalse(orphan.exists())
        self.assertEqual((outside / 'deep' / 'kept.txt').read_text(), 'kept')

    def test_the_record_is_bounded_and_an_unexpected_failure_is_a_record_not_an_error(self):
        for number in range(2, 30):
            generation(self.root, KEY, number, age=5)
        record = self.prune(now=time.time())
        self.assertEqual(len(record['kept']), gpu.PRUNE_ROWS)
        self.assertLess(len(json.dumps(record)), 4096)
        with mock.patch.object(gpu.ProbePrefixCache, 'owned_directory', side_effect=RuntimeError('unexpected')):
            record = self.prune()
        self.assertEqual(record['skipped'], 'RuntimeError: unexpected')


class TheThorsDeadEnd(unittest.TestCase):
    """The real cache: eight generations stop every checkout; after the housekeeping it works again."""
    setUp = fixtures.ProbePrefixReuseTests.setUp
    receipt = fixtures.ProbePrefixReuseTests.receipt
    cache = fixtures.ProbePrefixReuseTests.cache
    run_probe = fixtures.ProbePrefixReuseTests.run_probe

    def test_eight_generations_refuse_every_checkout_until_the_unnamed_ones_are_removed(self):
        first, prefix = self.run_probe()                                   # the generation the receipt names
        key = gpu.PROBE_GENERATION.fullmatch(prefix.name).group(1)
        orphans = [generation(self.owner.root, key, number) for number in range(1, 8)]
        (prefix / 'system.reg').write_text('a refusal: changed since it was closed')
        cache, receipt_ = self.cache()
        self.assertIsNone(cache.checkout(self.environment, receipt_))
        self.assertEqual(receipt_['probe_prefix_cache']['reuse_unavailable'], 'GPU prefix retained generation bound reached')
        cache.release()
        # The next launch is refused again: the receipt still names the refused generation.
        cache, receipt_ = self.cache()
        self.assertIsNone(cache.checkout(self.environment, receipt_))
        cache.release()
        record = gpu.prune_probe_prefixes(self.owner, census=mock.Mock(return_value={}),
                                          now=time.time() + gpu.PRUNE_MIN_AGE_SECONDS + 60)
        self.assertEqual((record['generations'], record['named'], record['removed']), (8, 1, 7))
        self.assertTrue(prefix.is_dir())                                   # named: preserved, as before
        second, fresh = self.run_probe()
        self.assertNotEqual(fresh, prefix)
        self.assertNotIn('reuse_unavailable', second['probe_prefix_cache'])
        self.assertTrue(second['probe_prefix_cache']['published_closed'])
        third, again = self.run_probe()                                    # and the new one is reused
        self.assertEqual(again, fresh)
        self.assertTrue(third['probe_prefix_cache']['reused'])
        # The refused generation is no longer named: it goes at the next launch's housekeeping.
        record = gpu.prune_probe_prefixes(self.owner, census=mock.Mock(return_value={}),
                                          now=time.time() + gpu.PRUNE_MIN_AGE_SECONDS + 60)
        self.assertEqual((record['generations'], record['named'], record['removed']), (2, 1, 1))
        self.assertFalse(prefix.exists())
        self.assertTrue(fresh.is_dir())

    def test_the_launch_calls_the_housekeeping_before_its_checks_and_records_it(self):
        source = (ROOT / 'android/guest/client_gpu_profile.py').read_text()
        call = "receipt['probe_prefix_housekeeping'] = prune_probe_prefixes(owner)"
        self.assertEqual(source.count(call), 1)
        self.assertLess(source.index(call), source.index("receipt['vulkan_probe'] = validate_vulkan_probe("))
        self.assertLess(source.index(call), source.index("remembered, memory['reason'] = take_remembered_pass("))


if __name__ == '__main__':
    unittest.main()
