"""Old branches removed from a fixed, reviewed list (tools/branch_cleanup.py).

Owner, 2026-12-25 20:36 EST: yes to "add a branch-cleanup workflow and run it in
dry mode only, so it lists the 32 branches already contained in main and deletes
nothing". The survey of 2026-12-26 found 65 branches: `main`, the two working
branches on the same commit, 31 with commits of their own, and 31 wholly
contained in `main`. 30 of those are listed for deletion; one is kept because two
files name it as the place of the removed native evidence.

These tests hold the rules of the tool without a network:
- the list cannot contradict itself, and it agrees with the survey it was made from;
- only a listed branch that still stands on the surveyed commit, that the default
  branch contains, that is not protected and has no open pull request is deleted;
- a branch that is not in the list is never touched;
- while a branch to keep is missing, the default branch has another name, or the
  default branch lacks a commit of a listed branch that has not moved, nothing is
  deleted;
- a dry run sends GET only, and a run that deletes sends nothing but GET and the
  deletion of a branch of its own plan.
"""
import contextlib
import copy
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import branch_cleanup  # noqa: E402

WORKFLOW = ROOT / '.github' / 'workflows' / 'armport-branch-cleanup.yml'
SURVEY = ROOT / 'armport' / 'housekeeping' / 'branch-survey-2026-12-26.json'
WORKING = ('x86/perf-round3', 'x86/perf-round1')
KEPT_ARCHIVE = 'archive/native-evidence-2026-10-20'


def sha(number):
    return '%040x' % number


MAIN = sha(0xabc)


def small_listing():
    return {'format': 1, 'repository': 'owner/repo', 'default_branch': 'main',
            'keep': [{'name': 'main', 'why': 'The default branch.'}, {'name': 'work', 'why': 'The working branch.'}],
            'delete': [{'name': 'old-a', 'sha': sha(1), 'what': 'An old one.'}, {'name': 'old-b', 'sha': sha(2), 'what': 'Another.'},
                       {'name': 'team/old-c', 'sha': sha(3), 'what': 'A third, with a slash in its name.'}]}


def small_live():
    """main, a working branch on the same commit, three old contained branches, and two with commits of their own."""
    rows = [('main', MAIN, None, None), ('work', MAIN, 0, 0), ('old-a', sha(1), 0, 40), ('old-b', sha(2), 0, 7),
            ('team/old-c', sha(3), 0, 300), ('own', sha(9), 3, 12), ('other-line', sha(8), 1, 5)]
    return {'default': 'main', 'pulls': [],
            'branches': [{'name': name, 'sha': commit, 'protected': False} for name, commit, ahead, behind in rows],
            'compare': {name: {'ahead': ahead, 'behind': behind, 'sha': commit, 'against': MAIN}
                        for name, commit, ahead, behind in rows if name != 'main'}}


def names(items):
    return [item['entry']['name'] for item in items]


def scratch(test):
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    return Path(folder.name)


def write_listing(test, document):
    path = scratch(test) / 'list.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


class TheList(unittest.TestCase):
    def setUp(self):
        self.listing = branch_cleanup.load_listing()
        self.survey = branch_cleanup.checked_live(json.loads(SURVEY.read_text(encoding='utf-8')))

    def test_thirty_go_and_four_stay(self):
        self.assertEqual(len(self.listing['delete']), 30)
        self.assertEqual([entry['name'] for entry in self.listing['keep']], ['main', *WORKING, KEPT_ARCHIVE])
        self.assertEqual(self.listing['default_branch'], 'main')
        self.assertEqual(self.listing['repository'], 'Russianranger/coh-android')

    def test_no_branch_is_listed_twice_or_both_ways(self):
        listed = [entry['name'] for entry in self.listing['keep'] + self.listing['delete']]
        self.assertEqual(len(listed), len(set(listed)))

    def test_every_branch_to_delete_was_contained_in_main_when_surveyed(self):
        live = {branch['name']: branch for branch in self.survey['branches']}
        for entry in self.listing['delete']:
            with self.subTest(branch=entry['name']):
                self.assertEqual(live[entry['name']]['sha'], entry['sha'])
                self.assertEqual(self.survey['compare'][entry['name']]['ahead'], 0)
                self.assertGreater(self.survey['compare'][entry['name']]['behind'], 0)
                self.assertFalse(live[entry['name']]['protected'])

    def test_no_branch_with_commits_of_its_own_is_listed(self):
        own = sorted(name for name, state in self.survey['compare'].items() if state['ahead'] > 0)
        self.assertEqual(len(own), 31)
        self.assertEqual(len([name for name in own if name.startswith('codex/')]), 27)
        self.assertIn('steamos', own)
        listed = {entry['name'] for entry in self.listing['delete']}
        self.assertEqual(listed & set(own), set())
        self.assertEqual([name for name in listed if name.startswith(('codex/', 'steamos'))], [])

    def test_the_working_branches_and_the_named_archive_are_not_to_delete(self):
        listed = {entry['name'] for entry in self.listing['delete']}
        for name in ('main', *WORKING, KEPT_ARCHIVE):
            self.assertNotIn(name, listed)
        # The archive branch is contained too; it stays because the tree names it as the place of the evidence.
        self.assertEqual(self.survey['compare'][KEPT_ARCHIVE]['ahead'], 0)
        manifest = json.loads((ROOT / 'EVIDENCE-MANIFEST.json').read_text(encoding='utf-8')) if (ROOT / 'EVIDENCE-MANIFEST.json').is_file() else None
        if manifest is not None:                        # not in the workflow's partial checkout
            self.assertEqual(manifest['archive_branch'], KEPT_ARCHIVE)

    def test_the_list_and_the_survey_give_the_reviewed_plan(self):
        plan = branch_cleanup.make_plan(self.listing, self.survey)
        self.assertEqual((len(plan['delete']), len(plan['keep']), len(plan['unlisted'])), (30, 4, 31))
        self.assertEqual((plan['changed'], plan['gone'], plan['held'], plan['problems']), ([], [], [], []))
        self.assertEqual(branch_cleanup.confirmation(plan), 'delete 30 branches')
        self.assertEqual(len(self.survey['branches']), 65)
        lines = branch_cleanup.describe(plan, False)
        self.assertTrue(lines[0].startswith('BRANCH CLEANUP: would delete 30 branches, each wholly contained in main ('))
        self.assertIn('35 other branches stay.', lines[0])
        for entry in self.listing['delete']:
            self.assertEqual(len([line for line in lines if line.startswith('  delete  ') and entry['name'] + ' ' in line and entry['sha'] in line]), 1)
        self.assertEqual(lines[-1], 'To carry this out: mode delete with the confirmation "delete 30 branches".')

    def test_a_list_that_contradicts_itself_is_refused(self):
        def refused(change):
            document = small_listing()
            change(document)
            with self.assertRaises(branch_cleanup.CleanupError):
                branch_cleanup.load_listing(write_listing(self, document))
        branch_cleanup.load_listing(write_listing(self, small_listing()))
        refused(lambda d: d.update(format=2))
        refused(lambda d: d.update(repository='nobody'))
        refused(lambda d: d.update(default_branch=''))
        refused(lambda d: d.update(keep=[]))
        refused(lambda d: d['keep'].pop(0))                                             # the default branch is not kept
        refused(lambda d: d['delete'].append({'name': 'work', 'sha': sha(5), 'what': 'x'}))      # to keep and to delete
        refused(lambda d: d['delete'].append(dict(d['delete'][0])))                          # twice
        refused(lambda d: d['delete'][0].update(sha='abc'))
        refused(lambda d: d['delete'][0].update(sha=sha(0xabcdef).upper()))
        refused(lambda d: d['delete'][0].pop('what'))
        refused(lambda d: d['delete'][0].update(extra=1))
        refused(lambda d: d['keep'][1].update(why=' '))
        for bad in ('', 'a b', '../x', 'x/../y', 'x.lock', 'refs/heads/.hidden', '-x', 'a//b', 'x?', 'x*', 'a~1', 'x:y'):
            refused(lambda d, bad=bad: d['delete'][0].update(name=bad))
        with self.assertRaises(branch_cleanup.CleanupError):
            branch_cleanup.load_listing(scratch(self) / 'missing.json')


class ThePlan(unittest.TestCase):
    def plan(self, change_live=None, change_list=None):
        listing, live = small_listing(), small_live()
        if change_list:
            change_list(listing)
        if change_live:
            change_live(live)
        return branch_cleanup.make_plan(listing, live)

    def test_as_surveyed_the_listed_branches_go_and_the_rest_stays(self):
        plan = self.plan()
        self.assertEqual(names(plan['delete']), ['old-a', 'old-b', 'team/old-c'])
        self.assertEqual([item['behind'] for item in plan['delete']], [40, 7, 300])
        self.assertEqual(names(plan['keep']), ['main', 'work'])
        self.assertEqual(sorted(item['branch']['name'] for item in plan['unlisted']), ['other-line', 'own'])
        self.assertEqual((plan['problems'], plan['default'], plan['default_sha']), ([], 'main', MAIN))

    def test_a_branch_that_is_not_in_the_list_is_left_alone_whatever_it_holds(self):
        def more(live):
            live['branches'].append({'name': 'later', 'sha': sha(4), 'protected': False})
            live['compare']['later'] = {'ahead': 0, 'behind': 99, 'sha': sha(4), 'against': MAIN}     # contained, and still not listed
        plan = self.plan(more)
        self.assertEqual(names(plan['delete']), ['old-a', 'old-b', 'team/old-c'])
        self.assertEqual(sorted(item['branch']['name'] for item in plan['unlisted']), ['later', 'other-line', 'own'])
        text = '\n'.join(branch_cleanup.describe(plan, False))
        self.assertIn('stays   later', text)
        self.assertIn('contained, 99 behind', text)
        self.assertIn('3 commits of its own, 12 behind', text)
        self.assertIn('stays   %-48s %s  1 commit of its own, 5 behind' % ('other-line', sha(8)[:9]), text)

    def test_a_listed_branch_that_moved_is_left_alone(self):
        def moved(live):
            live['branches'][2]['sha'] = sha(77)
            live['compare']['old-a'] = {'ahead': 0, 'behind': 1, 'sha': sha(77), 'against': MAIN}
        plan = self.plan(moved)
        self.assertEqual(names(plan['delete']), ['old-b', 'team/old-c'])
        self.assertEqual(names(plan['changed']), ['old-a'])
        self.assertEqual(plan['problems'], [])
        self.assertIn('LEFT ALONE, listed but moved: old-a', '\n'.join(branch_cleanup.describe(plan, False)))

    def test_a_listed_branch_that_is_gone_is_only_reported(self):
        def gone(live):
            del live['branches'][3]
            del live['compare']['old-b']
        plan = self.plan(gone)
        self.assertEqual(names(plan['delete']), ['old-a', 'team/old-c'])
        self.assertEqual([entry['name'] for entry in plan['gone']], ['old-b'])
        self.assertEqual(plan['problems'], [])

    def test_a_missing_branch_to_keep_is_a_problem(self):
        plan = self.plan(lambda live: live['branches'].pop(1))
        self.assertEqual(plan['problems'], ['A branch to keep is missing: work'])
        self.assertIn('With a problem above, apply deletes nothing.', branch_cleanup.describe(plan, False))

    def test_another_default_branch_is_a_problem(self):
        plan = self.plan(lambda live: live.update(default='work'))
        self.assertTrue(any(problem.startswith('The default branch is work') for problem in plan['problems']))

    def test_the_default_branch_is_never_deleted_whatever_the_list_says(self):
        def renamed(live):
            live['default'] = 'old-a'
        plan = self.plan(renamed)
        self.assertNotIn('old-a', names(plan['delete']))
        self.assertIn('The list asks to delete the default branch old-a', plan['problems'])

    def test_a_protected_branch_is_left_alone(self):
        plan = self.plan(lambda live: live['branches'][2].update(protected=True))
        self.assertEqual(names(plan['delete']), ['old-b', 'team/old-c'])
        self.assertEqual([(item['entry']['name'], item['reason']) for item in plan['held']], [('old-a', 'it is protected')])
        self.assertEqual(plan['problems'], [])

    def test_a_branch_with_an_open_pull_request_is_left_alone(self):
        def pulls(live):
            live['pulls'] = [{'number': 21, 'head': 'old-a', 'base': 'main'}, {'number': 22, 'head': 'own', 'base': 'team/old-c'},
                             {'number': 23, 'head': None, 'base': 'main'}]              # 23 comes from a fork
        plan = self.plan(pulls)
        self.assertEqual(names(plan['delete']), ['old-b'])
        self.assertEqual([(item['entry']['name'], item['reason']) for item in plan['held']],
                         [('old-a', 'pull request #21 is open on it'), ('team/old-c', 'pull request #22 is open on it')])

    def test_a_listed_branch_the_default_branch_no_longer_contains_stops_everything(self):
        plan = self.plan(lambda live: live['compare']['old-b'].update(ahead=2))
        self.assertEqual(plan['problems'], ['main no longer contains old-b: 2 of its commits are missing there'])
        self.assertNotIn('old-b', names(plan['delete']))

    def test_a_comparison_made_with_other_commits_does_not_count(self):
        for change in (lambda live: live['compare']['old-a'].update(against=sha(123)),
                       lambda live: live['compare']['old-a'].update(sha=sha(124)),
                       lambda live: live['compare'].pop('old-a')):
            plan = self.plan(change)
            self.assertEqual(plan['problems'], ['old-a was not compared with main as both stand now'])
            self.assertNotIn('old-a', names(plan['delete']))

    def test_the_plan_names_each_commit_in_full_and_how_to_bring_a_branch_back(self):
        lines = branch_cleanup.describe(self.plan(), False)
        self.assertEqual(lines[0], 'BRANCH CLEANUP: would delete 3 branches, each wholly contained in main (%s); 4 other branches stay.' % MAIN[:9])
        self.assertIn('  delete  %-48s %s  %4d behind  %s' % ('team/old-c', sha(3), 300, 'A third, with a slash in its name.'), lines)
        self.assertTrue(any('git push origin <commit>:refs/heads/<name>' in line for line in lines))
        self.assertEqual(lines[-1], 'To carry this out: mode delete with the confirmation "delete 3 branches".')
        self.assertTrue(branch_cleanup.describe(self.plan(), True)[0].startswith('BRANCH CLEANUP: deletes 3 branches'))
        done = self.plan(lambda live: (live['branches'].__delitem__(slice(2, 5)), [live['compare'].pop(n) for n in ('old-a', 'old-b', 'team/old-c')]))
        self.assertEqual(branch_cleanup.describe(done, False)[-1], 'Nothing is left to delete.')

    def test_a_survey_written_another_way_is_refused(self):
        branch_cleanup.checked_live(small_live())
        for change in (lambda live: live.pop('compare'), lambda live: live.update(default=''),
                       lambda live: live['branches'][0].update(sha='zz'), lambda live: live['branches'][0].update(protected='no'),
                       lambda live: live['compare']['own'].update(ahead=-1), lambda live: live['compare']['own'].pop('against'),
                       lambda live: live['pulls'].append({'number': 'x', 'head': None, 'base': 'main'})):
            live = small_live()
            change(live)
            with self.assertRaises(branch_cleanup.CleanupError):
                branch_cleanup.checked_live(live)
        twice = small_live()
        twice['branches'].append(dict(twice['branches'][2]))
        with self.assertRaises(branch_cleanup.CleanupError):
            branch_cleanup.make_plan(small_listing(), twice)


class FakeApi:
    """The API as a table of branches; records every request."""

    def __init__(self, live, fail_delete=None, lag=0, busy=None, move=None, vanish=None):
        self.default = live['default']
        self.branches = [dict(branch) for branch in live['branches']]
        self.pulls = [dict(pull) for pull in live['pulls']]
        self.state = {state['sha']: (state['ahead'], state['behind']) for state in live['compare'].values()}
        self.calls, self.fail_delete, self.lag, self.ghosts = [], fail_delete, lag, []
        self.busy = dict(busy or {})                 # {(method, path): [answers given before the request is carried out]}
        self.move = dict(move or {})                 # {name: commit it stands on when it is read just before its deletion}
        self.vanish = vanish                         # a branch nobody asked to delete that goes with the first deletion

    def rows(self):
        return [{'name': branch['name'], 'commit': {'sha': branch['sha']}, 'protected': branch['protected']} for branch in self.branches]

    def __call__(self, method, url, token, body=None):
        path = url.split('/repos/owner/repo', 1)[1].lstrip('/')
        self.calls.append((method, path))
        if self.busy.get((method, path)):
            return self.busy[(method, path)].pop(0)
        if method == 'GET' and path == '':
            return 200, {'default_branch': self.default}
        match = re.fullmatch(r'(branches|pulls\?state=open)[?&]per_page=(\d+)&page=(\d+)', path)
        if method == 'GET' and match:
            size, page = int(match.group(2)), int(match.group(3))
            if match.group(1) == 'branches':
                rows = self.rows()
                if self.lag:
                    self.lag -= 1
                    rows = rows + self.ghosts
            else:
                rows = [{'number': pull['number'], 'base': {'ref': pull['base']},
                         'head': {'ref': pull['head'] or pull.get('fork_ref', 'theirs'),
                                  'repo': {'full_name': 'owner/repo'} if pull['head'] else pull.get('fork_repo', {'full_name': 'fork/repo'})}}
                        for pull in self.pulls]
            return 200, rows[(page - 1) * size:page * size]
        match = re.fullmatch(r'compare/([0-9a-f]{40})\.\.\.([0-9a-f]{40})\?per_page=1', path)
        if method == 'GET' and match:
            default = next(branch['sha'] for branch in self.branches if branch['name'] == self.default)
            if match.group(1) != default:
                return 404, {'message': 'Not Found'}
            ahead, behind = (0, 0) if match.group(2) == default else self.state[match.group(2)]
            return 200, {'ahead_by': ahead, 'behind_by': behind, 'status': 'x'}
        if method == 'GET' and path.startswith('git/ref/heads/'):
            name = path[len('git/ref/heads/'):]
            for branch in self.branches:
                if branch['name'] == name:
                    branch['sha'] = self.move.pop(name, branch['sha'])
                    return 200, {'ref': 'refs/heads/' + name, 'object': {'sha': branch['sha'], 'type': 'commit'}}
            return 404, {'message': 'Not Found'}
        if method == 'DELETE' and path.startswith('git/refs/heads/'):
            name = path[len('git/refs/heads/'):]
            if name == self.fail_delete:
                return 422, {'message': 'Reference does not exist'}
            self.ghosts += [row for row in self.rows() if row['name'] == name]
            self.branches = [branch for branch in self.branches if branch['name'] not in (name, self.vanish)]
            self.vanish = None
            return 204, None
        raise AssertionError((method, path))


def github(fake, writes=False):
    waits = []
    api = branch_cleanup.GitHub('owner/repo', 'token', writes=writes, transport=fake, api='https://api.invalid', pause=waits.append)
    return api, waits


class TheRequests(unittest.TestCase):
    def test_a_dry_run_sends_get_only(self):
        fake = FakeApi(small_live())
        api, waits = github(fake)
        live = api.survey()
        self.assertEqual(live, small_live())
        self.assertEqual({method for method, path in fake.calls}, {'GET'})
        self.assertEqual(len([path for method, path in fake.calls if path.startswith('compare/')]), 6)
        self.assertEqual(waits, [])
        api.deletable = frozenset(['old-a'])
        for method, path in (('DELETE', 'git/refs/heads/old-a'), ('PATCH', 'branches/old-a'), ('POST', 'git/refs')):
            with self.assertRaises(branch_cleanup.CleanupError):
                api.call(method, path)
        self.assertEqual({method for method, path in fake.calls}, {'GET'})

    def test_a_run_that_deletes_sends_nothing_but_get_and_the_deletion_of_a_planned_branch(self):
        fake = FakeApi(small_live())
        api, waits = github(fake, writes=True)
        for path in ('git/refs/heads/old-a', 'git/refs/heads/main', 'git/refs/tags/v1', 'releases/1', 'git/refs/heads/', ''):
            with self.assertRaises(branch_cleanup.CleanupError):
                api.call('DELETE', path)                    # nothing is in a plan yet
        api.deletable = frozenset(['old-a', 'team/old-c'])
        for path in ('git/refs/heads/old-b', 'git/refs/heads/main', 'git/refs/heads/own', 'git/refs/heads/old-a/x', 'git/refs/tags/old-a',
                     'git/refs/heads/team', 'branches/old-a'):
            with self.assertRaises(branch_cleanup.CleanupError):
                api.call('DELETE', path)
        for method in ('PATCH', 'POST', 'PUT'):
            with self.assertRaises(branch_cleanup.CleanupError):
                api.call(method, 'git/refs/heads/old-a')
        with self.assertRaises(branch_cleanup.CleanupError):
            api.call('DELETE', 'git/refs/heads/old-a', {'force': True})
        self.assertEqual(fake.calls, [])
        self.assertTrue(api.delete_branch('team/old-c'))
        self.assertEqual(fake.calls, [('DELETE', 'git/refs/heads/team/old-c')])

    def test_a_pull_request_from_a_fork_does_not_hold_a_branch_of_the_same_name(self):
        live = small_live()
        live['pulls'] = [{'number': 31, 'head': None, 'base': 'main', 'fork_ref': 'old-a'},
                         {'number': 32, 'head': None, 'base': 'main', 'fork_ref': 'old-b', 'fork_repo': None},     # the fork is gone
                         {'number': 33, 'head': 'team/old-c', 'base': 'main'}]
        fake = FakeApi(live)
        api, waits = github(fake)
        seen = api.survey()
        self.assertEqual(seen['pulls'], [{'number': 31, 'base': 'main', 'head': None}, {'number': 32, 'base': 'main', 'head': None},
                                         {'number': 33, 'base': 'main', 'head': 'team/old-c'}])
        plan = branch_cleanup.make_plan(small_listing(), seen)
        self.assertEqual(names(plan['delete']), ['old-a', 'old-b'])
        self.assertEqual(names(plan['held']), ['team/old-c'])

    def test_every_page_is_read(self):
        live = small_live()
        for number in range(230):
            live['branches'].append({'name': 'many/%03d' % number, 'sha': sha(1000 + number), 'protected': False})
            live['compare']['many/%03d' % number] = {'ahead': 1, 'behind': 1, 'sha': sha(1000 + number), 'against': MAIN}
        fake = FakeApi(live)
        api, waits = github(fake)
        self.assertEqual(len(api.branches()), 237)
        self.assertEqual([path for method, path in fake.calls], ['branches?per_page=100&page=%d' % page for page in (1, 2, 3)])

    def test_a_refused_listing_or_comparison_is_an_error_not_an_empty_plan(self):
        for refused in ('', 'branches?per_page=100&page=1', 'pulls?state=open&per_page=100&page=1',
                        'compare/%s...%s?per_page=1' % (MAIN, sha(2))):
            fake = FakeApi(small_live(), busy={('GET', refused): [(500, {'message': 'no'})]})
            api, waits = github(fake)
            with self.assertRaises(branch_cleanup.CleanupError):
                api.survey()

    def test_deleting_needs_the_exact_phrase(self):
        for phrase in ('', 'delete', 'delete 2 branches', 'delete 3 releases', 'DELETE 3 BRANCHES', 'yes'):
            fake = FakeApi(small_live())
            api, waits = github(fake, writes=True)
            with self.assertRaises(branch_cleanup.CleanupError):
                branch_cleanup.carry_out(api, small_listing(), phrase, out=lambda line: None)
            self.assertEqual({method for method, path in fake.calls}, {'GET'})

    def test_with_the_phrase_the_listed_branches_go_and_the_others_are_checked_again(self):
        fake = FakeApi(small_live())
        api, waits = github(fake, writes=True)
        lines = []
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lines.append)
        self.assertTrue(ok)
        self.assertEqual([path for method, path in fake.calls if method == 'DELETE'],
                         ['git/refs/heads/old-a', 'git/refs/heads/old-b', 'git/refs/heads/team/old-c'])
        self.assertEqual(sorted(branch['name'] for branch in fake.branches), ['main', 'other-line', 'own', 'work'])
        self.assertEqual(record['done'], {'branches': ['old-a', 'old-b', 'team/old-c'], 'moved': [], 'failed': None,
                                          'left_after': 4, 'problems_after': []})
        self.assertEqual(waits, [1, 1, 1])              # a second's rest after each deletion
        self.assertIn('deleted team/old-c (%s)' % sha(3), lines)
        self.assertEqual(api.deletable, frozenset())
        # Each branch is read once more just before it goes.
        order = [path for method, path in fake.calls if path.startswith(('git/ref/heads/', 'git/refs/heads/'))]
        self.assertEqual(order, ['git/ref/heads/old-a', 'git/refs/heads/old-a', 'git/ref/heads/old-b', 'git/refs/heads/old-b',
                                 'git/ref/heads/team/old-c', 'git/refs/heads/team/old-c'])

    def test_a_branch_that_moved_while_the_run_went_on_is_left_alone(self):
        fake = FakeApi(small_live(), move={'old-b': sha(55)})
        api, waits = github(fake, writes=True)
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertTrue(ok)
        self.assertEqual(record['done']['branches'], ['old-a', 'team/old-c'])
        self.assertEqual(record['done']['moved'], ['old-b'])
        self.assertIn('old-b', [branch['name'] for branch in fake.branches])
        self.assertNotIn(('DELETE', 'git/refs/heads/old-b'), fake.calls)

    def test_a_problem_blocks_every_deletion(self):
        live = small_live()
        live['branches'].pop(1)                             # the working branch is gone
        fake = FakeApi(live)
        api, waits = github(fake, writes=True)
        with self.assertRaises(branch_cleanup.CleanupError) as caught:
            branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertIn('A branch to keep is missing: work', str(caught.exception))
        self.assertEqual({method for method, path in fake.calls}, {'GET'})

    def test_the_first_refused_deletion_stops_the_run(self):
        fake = FakeApi(small_live(), fail_delete='old-b')
        api, waits = github(fake, writes=True)
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertFalse(ok)
        self.assertEqual((record['done']['branches'], record['done']['failed']), (['old-a'], 'old-b'))
        self.assertIn('team/old-c', [branch['name'] for branch in fake.branches])
        self.assertEqual(len([call for call in fake.calls if call[0] == 'DELETE']), 2)

    def test_an_answer_that_says_too_fast_is_waited_out(self):
        slow = (403, {'message': 'You have exceeded a secondary rate limit', 'retry_after': 7})
        fake = FakeApi(small_live(), busy={('DELETE', 'git/refs/heads/old-a'): [slow]})
        api, waits = github(fake, writes=True)
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertTrue(ok)
        self.assertEqual(waits[:3], [1, 7, 1])
        self.assertEqual(record['done']['branches'], ['old-a', 'old-b', 'team/old-c'])

    def test_too_fast_three_times_stops_the_run(self):
        slow = (429, {'message': 'rate limit', 'retry_after': None})
        fake = FakeApi(small_live(), busy={('DELETE', 'git/refs/heads/old-a'): [slow, slow, slow]})
        api, waits = github(fake, writes=True)
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertFalse(ok)
        self.assertEqual((record['done']['branches'], record['done']['failed']), ([], 'old-a'))
        self.assertEqual(waits, [1, 60, 1, 60, 1])
        self.assertEqual(len(fake.branches), 7)

    def test_a_plain_refusal_is_not_tried_again(self):
        fake = FakeApi(small_live(), busy={('DELETE', 'git/refs/heads/old-a'): [(403, {'message': 'Resource not accessible by integration', 'retry_after': None})]})
        api, waits = github(fake, writes=True)
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertFalse(ok)
        self.assertEqual(len([call for call in fake.calls if call[0] == 'DELETE']), 1)
        self.assertEqual(waits, [1])

    def test_a_listing_that_lags_behind_is_read_again(self):
        fake = FakeApi(small_live())
        api, waits = github(fake, writes=True)
        original = fake.__call__

        def lagging(method, url, token, body=None):
            if method == 'DELETE' and url.endswith('team/old-c'):
                fake.lag = 2                                    # the next two listings still show what was deleted
            return original(method, url, token, body)
        api.transport = lagging
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertTrue(ok)
        self.assertEqual(record['done']['problems_after'], [])
        self.assertEqual(waits.count(branch_cleanup.LOOK_SECONDS), 2)

    def test_a_deleted_branch_that_stays_listed_is_reported(self):
        fake = FakeApi(small_live(), lag=99)
        api, waits = github(fake, writes=True)
        ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
        self.assertFalse(ok)
        self.assertEqual(len(record['done']['problems_after']), 3)
        self.assertEqual(waits.count(branch_cleanup.LOOK_SECONDS), branch_cleanup.LOOKS - 1)

    def test_a_branch_that_was_not_to_be_deleted_and_is_gone_afterwards_is_reported(self):
        for name, sentence in (('work', 'A branch to keep is gone: work'), ('own', 'A branch that was not to be deleted is gone: own')):
            fake = FakeApi(small_live(), vanish=name)
            api, waits = github(fake, writes=True)
            ok, record = branch_cleanup.carry_out(api, small_listing(), 'delete 3 branches', out=lambda line: None)
            self.assertFalse(ok)
            self.assertEqual(record['done']['problems_after'], [sentence])

    def test_a_branch_name_goes_into_the_address_whole(self):
        self.assertEqual(branch_cleanup.ref_path('armport/m3-review15'), 'git/refs/heads/armport/m3-review15')
        self.assertEqual(branch_cleanup.ref_path('a b#c'), 'git/refs/heads/a%20b%23c')

    def test_the_command_line_plans_from_a_file_without_a_token(self):
        folder = scratch(self)
        (folder / 'list.json').write_text(json.dumps(small_listing()), encoding='utf-8')
        (folder / 'live.json').write_text(json.dumps(small_live()), encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = branch_cleanup.main(['plan', '--list', str(folder / 'list.json'), '--repository', 'owner/repo',
                                          '--live', str(folder / 'live.json'), '--save', str(folder / 'saved.json')])
        self.assertEqual((status, err.getvalue()), (0, ''))
        self.assertIn('would delete 3 branches', out.getvalue())
        self.assertIn('::notice title=ArmPort branch cleanup::', out.getvalue())
        self.assertEqual(json.loads((folder / 'saved.json').read_text(encoding='utf-8')), small_live())
        refusals = (
            (['plan', '--list', str(folder / 'list.json'), '--repository', 'someone/else', '--live', str(folder / 'live.json')], 'The list is for owner/repo'),
            (['apply', '--list', str(folder / 'list.json'), '--repository', 'owner/repo', '--live', str(folder / 'live.json')], 'apply reads the branches from the API'),
            (['apply', '--list', str(folder / 'list.json'), '--repository', 'owner/repo', '--save', str(folder / 'again.json')], 'apply reads the branches from the API'),
            (['plan', '--list', str(folder / 'list.json'), '--repository', 'owner/repo', '--live', str(folder / 'nothing.json')], 'The survey cannot be read'))
        for arguments, sentence in refusals:
            err = io.StringIO()
            # No object that could reach the network is made on any of these paths.
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), \
                    mock.patch.object(branch_cleanup, 'GitHub', side_effect=AssertionError('no request is made here')):
                self.assertEqual(branch_cleanup.main(arguments), 2)
            self.assertIn(sentence, err.getvalue())
        broken = small_live()
        broken['branches'].pop(1)
        (folder / 'live.json').write_text(json.dumps(broken), encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(branch_cleanup.main(['plan', '--list', str(folder / 'list.json'), '--repository', 'owner/repo',
                                                  '--live', str(folder / 'live.json')]), 1)


class TheWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding='utf-8')
        head, jobs = self.text.split('\njobs:\n', 1)
        self.head = head
        parts = re.split(r'\n  (?=[a-z-]+:\n)', '\n' + jobs)
        self.jobs = {part.split(':', 1)[0].strip(): part for part in parts if part.strip()}

    def test_it_starts_by_dispatch_only_and_dry(self):
        self.assertEqual(re.findall(r'^on:\n((?:  .*\n)+)', self.head, re.M)[0].split('\n')[0], '  workflow_dispatch:')
        self.assertNotRegex(self.head, r'\n  (push|pull_request|schedule|workflow_run):')
        self.assertIn('options: [dry-run, delete]', self.head)
        self.assertIn('default: dry-run', self.head)
        self.assertRegex(self.head, r'\npermissions:\n  contents: read\n')

    def test_the_dry_run_has_no_token_that_may_write(self):
        self.assertEqual(sorted(self.jobs), ['delete', 'plan'])
        plan, delete = self.jobs['plan'], self.jobs['delete']
        self.assertNotIn('write', plan)
        self.assertIn('python3 tools/branch_cleanup.py plan', plan)
        self.assertNotIn('apply', plan)
        self.assertEqual(len(re.findall(r'contents: write', self.text)), 1)
        self.assertIn('contents: write', delete)
        self.assertIn("    if: inputs.mode == 'delete'\n", delete)
        self.assertIn('    needs: plan\n', delete)
        self.assertIn("github.ref != format('refs/heads/{0}', github.event.repository.default_branch)", delete)
        self.assertLess(delete.index('default_branch'), delete.index('actions/checkout'))
        self.assertIn('python3 tools/branch_cleanup.py apply --confirm "$CONFIRM"', delete)
        self.assertEqual(len(re.findall(r'branch_cleanup\.py apply', self.text)), 1)

    def test_the_tests_run_before_any_request_and_the_checkout_has_what_they_read(self):
        plan = self.jobs['plan']
        self.assertLess(plan.index("test_branch_cleanup.py' -v"), plan.index('branch_cleanup.py plan'))
        for job in self.jobs.values():
            self.assertIn('persist-credentials: false', job)
            for needed in ('/tools/branch_cleanup.py', '/armport/housekeeping/', '/armport/tests/test_branch_cleanup.py',
                           '/.github/workflows/armport-branch-cleanup.yml'):
                self.assertIn(needed, job)


if __name__ == '__main__':
    unittest.main()
