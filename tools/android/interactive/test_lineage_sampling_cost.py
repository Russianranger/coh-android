"""14.0.20: the optional Wine ownership sample continues where it stopped, and costs less.

Thor, 2026-12-22 (37 minutes): 152 of 155 samples ended on their one second, always at the same
place, because every sample began again at the first process; 30,348 namespace proofs, each
reading the diagnostic's own identity eight times. What a proof requires is unchanged: the
existing tests in test_device_cleanup_lineage run unmodified. Here: the cost and the cursor.
"""
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
# The fixture is the existing lineage suite's own (tools/android/atlasgame, whose folder keeps a
# fixed list of its test files; this file is therefore here).
sys.path[:0] = [str(ROOT / 'android/guest'), str(ROOT / 'tools/android/atlasgame')]
import game_device_diagnostic as guest
import test_device_cleanup_lineage as fixture


class Clock:
    """time.monotonic for the module under test: every read of a proc file costs `step`."""
    def __init__(self):
        self.now, self.step = 1000.0, 0.0
    def __call__(self):
        return self.now


class SamplingCost(unittest.TestCase):
    setUp = fixture.CleanupLineageTests.setUp
    write_stat = fixture.CleanupLineageTests.write_stat
    write_status = fixture.CleanupLineageTests.write_status
    write_process = fixture.CleanupLineageTests.write_process
    dead_leader = fixture.CleanupLineageTests.dead_leader
    deny_worker = fixture.CleanupLineageTests.deny_worker
    assert_signal_rejected = fixture.CleanupLineageTests.assert_signal_rejected
    missing_global_namespace_links = fixture.CleanupLineageTests.missing_global_namespace_links

    def more_groups(self, count, workers=2, missing_links=False):
        """`count` more Wine processes (pid 1000, 1100, ...) of this session, each with `workers` threads."""
        made = []
        for index in range(count):
            pid = 1000 + 100 * index
            group = self.root / str(pid)
            self.write_process(group, dict(pid=pid, state='S', parent=1, starttime=20 + index, process_group=pid, session=pid),
                               dict(uid=42, pid=pid, tgid=pid, namespace_pids=[pid]))
            for worker in range(workers):
                tid = pid + worker
                task = group / 'task' / str(tid)
                self.write_process(task, dict(pid=tid, state='S', parent=1, starttime=20 + index, process_group=pid, session=pid),
                                   dict(uid=42, pid=tid, tgid=pid, namespace_pids=[tid]))
                if missing_links:
                    (task / 'ns/pid').unlink()
            if missing_links:
                (group / 'ns/pid').unlink()
            made.append((pid, 20 + index))
        return made

    def counted(self):
        """Patches that count every proc file read, by file name and by /proc/self or not."""
        counts = {'self': 0, 'other': 0, 'readlink': 0}
        owner_class = guest.DeviceWineProcessOwner
        real_stat, real_status = guest.base.WineProcessOwner.process_stat, guest.base.WineProcessOwner.status
        real_link = os.readlink
        def stat(path):
            counts['self' if Path(path).name == 'self' else 'other'] += 1
            return real_stat(path)
        def status(path):
            counts['self' if Path(path).name == 'self' else 'other'] += 1
            return real_status(path)
        def link(path, *rest):
            counts['readlink'] += 1
            return real_link(path, *rest)
        return counts, [patch.object(guest.base.WineProcessOwner, 'process_stat', staticmethod(stat)),
                        patch.object(guest.base.WineProcessOwner, 'status', staticmethod(status)),
                        patch.object(guest.os, 'readlink', link)]

    def sample(self, owner=None, clock=None):
        owner = owner or self.owner
        owner.live_lineage['next_sample'] = 0
        owner.observe_live_lineage((clock.now if clock else time.monotonic()) + 1, prefix=self.prefix)

    def test_the_diagnostics_own_identity_is_read_twice_a_sample_not_eight_times_a_proof(self):
        self.missing_global_namespace_links()
        groups = self.more_groups(6, workers=5, missing_links=True)
        counts, patches = self.counted()
        with patch.object(guest.os, 'getpid', return_value=900), patches[0], patches[1], patches[2]:
            self.sample()
        registry = self.owner.live_lineage
        self.assertEqual((registry['samples'], registry['unavailable_samples'], registry['partial_samples']), (1, 0, 0))
        self.assertEqual(len(registry['groups']), 7)
        self.assertEqual(sum(len(row['workers']) for row in registry['groups'].values()), 1 + 6 * 5)
        proofs = registry['direct_pid_status_namespace_observations']
        self.assertEqual(proofs, 2 * 7 + 2 * 31)                  # every leader and every worker, before and after
        # Its own stat and status: once when the sample begins (with the look for its own link) and
        # once, fresh, when it ends. Before: eight reads for each of the 76 proofs.
        self.assertLessEqual(counts['self'], 8)
        # And what one proof reads of the process it is about did not get smaller.
        self.assertGreaterEqual(counts['other'], proofs * 3)
        self.assertIsNone(self.owner.sample_memo)                 # the memo lived on the sample's copy only

    def test_the_cleanup_reads_its_own_identity_fresh_at_every_step_as_before(self):
        own, own_stat, own_status = self.missing_global_namespace_links()
        with patch.object(guest.os, 'getpid', return_value=900):
            self.sample()
            self.assertEqual(len(self.owner.live_lineage['groups']), 1)
            self.dead_leader()
            counts, patches = self.counted()
            with patches[0], patches[1], patches[2], self.deny_worker():
                self.assertIsNotNone(self.owner.inspect(123, time.monotonic() + 1))
            self.assertGreaterEqual(counts['self'], 8)             # no memo outside a sample
            # A changed identity is seen at once (the sample's memo is long gone).
            self.write_stat(own, dict(own_stat, starttime=2))
            self.assert_signal_rejected()

    def test_an_identity_that_changed_during_a_sample_keeps_nothing_that_sample_wrote(self):
        own, own_stat, own_status = self.missing_global_namespace_links()
        self.more_groups(2, missing_links=True)
        real = guest.DeviceWineProcessOwner.remember_live_group
        def remember_then_change(owner, identity, prefix, deadline):
            real(owner, identity, prefix, deadline)
            if identity['proc_pid'] == 1100:                       # the last group of the pass
                self.write_stat(own, dict(own_stat, starttime=2))
        with patch.object(guest.os, 'getpid', return_value=900), \
                patch.object(guest.DeviceWineProcessOwner, 'remember_live_group', remember_then_change):
            self.sample()
        registry = self.owner.live_lineage
        self.assertEqual(registry['groups'], {})
        self.assertEqual((registry['samples'], registry['unavailable_samples']), (0, 1))
        self.assertEqual(registry['last_unavailable_type'], 'DiagnosticError')

    def test_a_pass_goes_on_where_the_last_sample_stopped(self):
        groups = self.more_groups(8)
        clock = Clock()
        real = guest.DeviceWineProcessOwner.remember_live_group
        def slow(owner, identity, prefix, deadline):
            real(owner, identity, prefix, deadline)
            clock.now += 0.3                                        # three groups fit in one second
        seen = []
        with patch.object(guest.time, 'monotonic', clock), \
                patch.object(guest.DeviceWineProcessOwner, 'remember_live_group', slow):
            for _ in range(3):
                self.sample(clock=clock)
                seen.append(sorted(key[0] for key in self.owner.live_lineage['groups']))
                clock.now += 15
        registry = self.owner.live_lineage
        # Lowest process ids first; each sample adds what fits and leaves the rest for the next.
        self.assertEqual(seen[0], [123, 1000, 1100, 1200])
        self.assertEqual(seen[1], [123, 1000, 1100, 1200, 1300, 1400, 1500, 1600])
        self.assertEqual(seen[2], [123, 1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700])
        self.assertEqual((registry['partial_samples'], registry['passes'], registry['samples'],
                          registry['unavailable_samples']), (2, 1, 1, 0))
        self.assertEqual(registry['pending'], [])
        self.assertIsNone(registry['last_unavailable_type'])       # running out of the second is not a failure

    def test_a_group_the_second_ran_out_in_is_the_first_thing_the_next_sample_looks_at(self):
        self.more_groups(3, workers=4)
        clock = Clock()
        real = guest.DeviceWineProcessOwner.lineage_environment
        def slow(owner, path, prefix):
            if path.parent.name == 'task' and path.parent.parent.name == '1100':
                clock.now += 0.4                                    # this group alone needs more than what is left
            return real(owner, path, prefix)
        with patch.object(guest.time, 'monotonic', clock), \
                patch.object(guest.DeviceWineProcessOwner, 'lineage_environment', slow):
            self.sample(clock=clock)
            registry = self.owner.live_lineage
            self.assertEqual(sorted(key[0] for key in registry['groups']), [123, 1000])
            self.assertEqual(registry['pending'][-1], 1100)          # next in line
            self.assertEqual((registry['partial_samples'], registry['unavailable_samples']), (1, 0))
            clock.now += 15
        self.sample()                                                # an ordinary second is enough for it
        self.assertEqual(sorted(key[0] for key in registry['groups']), [123, 1000, 1100, 1200])
        self.assertEqual((registry['passes'], registry['samples']), (1, 1))

    def test_a_failure_in_one_sample_of_a_pass_keeps_the_pass_from_counting_as_clean(self):
        self.more_groups(4)
        clock = Clock()
        real = guest.DeviceWineProcessOwner.remember_live_group
        def slow(owner, identity, prefix, deadline):
            if identity['proc_pid'] == 1000:
                raise PermissionError(13, 'unreadable')
            real(owner, identity, prefix, deadline)
            clock.now += 0.4
        with patch.object(guest.time, 'monotonic', clock), \
                patch.object(guest.DeviceWineProcessOwner, 'remember_live_group', slow):
            self.sample(clock=clock); clock.now += 15
            self.sample(clock=clock)
        registry = self.owner.live_lineage
        self.assertEqual(sorted(key[0] for key in registry['groups']), [123, 1100, 1200, 1300])
        self.assertEqual((registry['passes'], registry['samples'], registry['unavailable_samples']), (1, 0, 1))
        # The next pass, without the failure, counts.
        clock.now += 15
        self.sample()
        self.assertEqual((registry['passes'], registry['samples']), (2, 1))
        self.assertIn((1000, 20), registry['groups'])

    def test_a_process_that_ended_or_began_between_two_samples_of_a_pass_is_handled(self):
        self.more_groups(6)
        clock = Clock()
        real = guest.DeviceWineProcessOwner.remember_live_group
        def slow(owner, identity, prefix, deadline):
            real(owner, identity, prefix, deadline)
            clock.now += 0.3
        with patch.object(guest.time, 'monotonic', clock), \
                patch.object(guest.DeviceWineProcessOwner, 'remember_live_group', slow):
            self.sample(clock=clock)
            import shutil
            shutil.rmtree(self.root / '1400')                       # in the list still, and gone
            late = self.root / '90'                                 # began after the list was read
            self.write_process(late, dict(pid=90, state='S', parent=1, starttime=50, process_group=90, session=90),
                               dict(uid=42, pid=90, tgid=90, namespace_pids=[90]))
            self.write_process(late / 'task/91', dict(pid=91, state='S', parent=1, starttime=50, process_group=90, session=90),
                               dict(uid=42, pid=91, tgid=90, namespace_pids=[91]))
            clock.now += 15
            self.sample(clock=clock)
            registry = self.owner.live_lineage
            self.assertEqual(registry['unavailable_samples'], 0)
            self.assertNotIn((1400, 24), registry['groups'])
            self.assertNotIn((90, 50), registry['groups'])           # not in this pass's list
            clock.now += 15
            self.sample(clock=clock); clock.now += 15
            self.sample(clock=clock)
        self.assertIn((90, 50), self.owner.live_lineage['groups'])   # the next pass has it
        self.assertEqual(self.owner.live_lineage['unavailable_samples'], 0)

    def test_a_changed_prefix_drops_the_list_with_the_proofs(self):
        self.more_groups(2)
        self.sample()
        self.owner.live_lineage['pending'] = [7, 8]
        self.owner.live_lineage['next_sample'] = 0
        self.owner.observe_live_lineage(time.monotonic() + 1, prefix='/another/prefix')
        registry = self.owner.live_lineage
        self.assertEqual((registry['groups'], registry['pending'], registry['prefix']), ({}, [], None))

    def test_the_receipt_has_the_counters_and_not_the_list(self):
        self.more_groups(2)
        self.sample()
        self.owner.live_lineage['pending'] = [5, 6, 7]
        self.owner.record_lineage_receipt()
        observation = self.owner.receipt['live_lineage_observation']
        self.assertEqual((observation['partial_samples'], observation['passes'], observation['left_of_the_last_pass']), (0, 1, 3))
        for name in ('pending', 'pass_unavailable', 'groups', 'prefix', 'next_sample'):
            self.assertNotIn(name, observation)


if __name__ == '__main__':
    unittest.main()
