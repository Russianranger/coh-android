"""Old releases removed from a fixed, reviewed list (tools/release_cleanup.py).

On 2026-12-25 the repository had 129 releases with 67 GB of files. The owner
asked for a cleanup and for a dry run first. Deleting a release cannot be undone,
and five releases that look like leftovers hold files the build fetches, so these
tests cover, without a network:

- the list: seven kept, 122 to delete, nothing twice, nothing of another kind,
  and every release the code depends on among the seven;
- the plan: only listed releases that are still as surveyed are deleted; a
  changed, unlisted or build-needed release is left alone; a missing release to
  keep, or a missing fetched file, blocks everything;
- the requests: a dry run sends GET only; deleting needs the exact phrase, stops
  at the first failure, and looks again afterwards;
- the workflow: dispatch only, dry run by default, deleting from the default
  branch only.
"""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import release_cleanup  # noqa: E402

WORKFLOW = ROOT / '.github' / 'workflows' / 'armport-release-cleanup.yml'
BUILD = ROOT / '.github' / 'workflows' / 'armport-build.yml'
PACKS = ROOT / 'android' / 'app' / 'src' / 'main' / 'java' / 'io' / 'github' / 'russianranger' / 'cohdiagnostic' / 'AssetPackStore.java'
KEPT = ['coh-atlas-gameplay-v14.0.21', 'coh-atlas-gameplay-v14.0.20', 'coh-atlas-gameplay-v0.13.36', 'pipeline-inputs-v1',
        'reference-assets-2026-09-25', 'coh-assets-v1.0.0', 'coh-navigation-maps-v1.2.0']


def release(number, tag, sizes=(10, 20), draft=False, first_file=None, body=''):
    """A live release as tools.release_cleanup.live_release returns it."""
    first = number * 10 if first_file is None else first_file
    assets = [{'id': first + index, 'name': 'file-%d' % index, 'size': size} for index, size in enumerate(sizes)]
    return {'id': number, 'tag': tag, 'name': tag, 'draft': draft, 'body': body, 'assets': assets, 'bytes': sum(sizes)}


def small_listing():
    """Two releases to keep (one holding a fetched file, one a file to delete) and three to delete."""
    return {
        'format': 1, 'repository': 'owner/repo',
        'keep': [{'id': 1, 'tag': 'pipeline-inputs-v1', 'assets': 2, 'bytes': 30, 'why': 'the inputs', 'must_hold': [10], 'label': True},
                 {'id': 2, 'tag': 'coh-atlas-gameplay-v9.0.2', 'assets': 2, 'bytes': 30, 'why': 'current'}],
        'delete_files': [{'release_id': 1, 'asset_id': 11, 'name': 'file-1', 'bytes': 20, 'why': 'half an upload'}],
        'delete': [{'id': 3, 'tag': 'coh-atlas-gameplay-v9.0.0', 'assets': 2, 'bytes': 30},
                   {'id': 4, 'tag': 'coh-atlas-gameplay-v9.0.1', 'assets': 2, 'bytes': 30},
                   {'id': 5, 'tag': 'coh-navigation-maps-v1.0.0', 'assets': 2, 'bytes': 30}],
    }


def small_live():
    return [release(1, 'pipeline-inputs-v1'), release(2, 'coh-atlas-gameplay-v9.0.2'), release(3, 'coh-atlas-gameplay-v9.0.0'),
            release(4, 'coh-atlas-gameplay-v9.0.1'), release(5, 'coh-navigation-maps-v1.0.0')]


FETCHED = {10: 'pins.json'}
PLACEHOLDER = 'untagged-5105ae5e41ef8f13e80d'


def draft_listing():
    """small_listing with its first release to keep a draft, as the one with the reviewed game data is."""
    listing = small_listing()
    listing['keep'][0].update(tag='reference-assets-2026-09-25', draft=True)
    return listing


def draft_live(tag='reference-assets-2026-09-25', body=''):
    live = small_live()
    live[0] = release(1, tag, draft=True, body=body)
    return live


def scratch(test):
    folder = tempfile.TemporaryDirectory(prefix='release-cleanup-test-')
    test.addCleanup(folder.cleanup)
    return Path(folder.name)


def write_listing(test, document):
    path = scratch(test) / 'list.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


class TheList(unittest.TestCase):
    def setUp(self):
        self.listing = release_cleanup.load_listing()

    def test_seven_stay_and_122_go(self):
        self.assertEqual([entry['tag'] for entry in self.listing['keep']], KEPT)
        self.assertEqual(len(self.listing['delete']), 122)
        self.assertEqual(sum(entry['bytes'] for entry in self.listing['delete']), 50622051850)
        self.assertEqual(self.listing['repository'], 'Russianranger/coh-android')
        kinds = {}
        for entry in self.listing['delete']:
            kinds[entry['tag'].rsplit('-v', 1)[0]] = kinds.get(entry['tag'].rsplit('-v', 1)[0], 0) + 1
        self.assertEqual(kinds, {'coh-atlas-gameplay': 117, 'coh-navigation-maps': 2, 'coh-native-combined': 3})

    def test_nothing_is_listed_twice_or_both_ways(self):
        entries = self.listing['keep'] + self.listing['delete']
        self.assertEqual(len({entry['id'] for entry in entries}), 129)
        self.assertEqual(len({entry['tag'] for entry in entries}), 129)

    def test_only_old_apks_old_map_packs_and_the_frozen_track_go(self):
        for entry in self.listing['delete']:
            self.assertTrue(any(kind.fullmatch(entry['tag']) for kind in release_cleanup.DELETABLE), entry['tag'])
        going = {entry['tag'] for entry in self.listing['delete']}
        self.assertEqual({tag for tag in going if tag.startswith('coh-navigation-maps')},
                         {'coh-navigation-maps-v1.0.0', 'coh-navigation-maps-v1.1.0'})
        for tag in KEPT + ['coh-assets-v1.0.0', 'pipeline-inputs-v1']:
            self.assertNotIn(tag, going)

    def test_the_release_the_pins_live_in_stays(self):
        # Written so that a later pins release (or a later pack, below) needs no change here: it is
        # in neither list then, and what is in neither list is left alone.
        pins = json.loads(release_cleanup.PINS.read_text(encoding='utf-8'))
        self.assertNotIn(pins['release_tag'], [entry['tag'] for entry in self.listing['delete']])
        self.assertFalse(any(kind.fullmatch(pins['release_tag']) for kind in release_cleanup.DELETABLE))

    def test_the_apk_every_build_starts_from_stays(self):
        builder = release_cleanup.APK_BUILDER.read_text(encoding='utf-8')
        donor = re.search(r"^DONOR_RELEASE = '([^']+)'$", builder, re.M).group(1)
        number = int(re.search(r'^DONOR_ASSET_ID = (\d+)$', builder, re.M).group(1))
        entry = next(entry for entry in self.listing['keep'] if entry['tag'] == donor)
        self.assertIn(number, entry['must_hold'])
        version = re.search(r"^VERSION_NAME, VERSION_CODE = '([^']+)'", builder, re.M).group(1)
        self.assertNotIn('coh-atlas-gameplay-v' + version, [entry['tag'] for entry in self.listing['delete']],
                         'the version being built is never in the delete list')

    def test_the_file_the_build_restores_its_game_data_from_stays(self):
        numbers = set(re.findall(r'--release-asset-id (\d+)', BUILD.read_text(encoding='utf-8')))
        self.assertEqual(len(numbers), 1)
        number = int(numbers.pop())
        holders = [entry for entry in self.listing['keep'] if number in entry.get('must_hold', [])]
        self.assertEqual([entry['tag'] for entry in holders], ['reference-assets-2026-09-25'])
        self.assertTrue(holders[0]['draft'])
        self.assertNotIn(number, [entry['asset_id'] for entry in self.listing['delete_files']])

    @unittest.skipUnless(PACKS.is_file(), 'the app sources are not in this partial checkout')
    def test_the_packs_the_app_imports_stay(self):
        text = PACKS.read_text(encoding='utf-8')
        going = [entry['tag'] for entry in self.listing['delete']]
        names = set(re.findall(r'COH-(Assets|Navigation-Maps)-(\d+\.\d+\.\d+)', text))
        self.assertEqual(len(names), 2, names)
        for name, version in names:
            self.assertNotIn('coh-%s-v%s' % (name.lower(), version), going)

    def test_every_file_the_build_fetches_by_id_is_in_a_release_that_stays(self):
        fetched = release_cleanup.fetched_by_id()
        self.assertIn(635975286, fetched)
        self.assertIn(588984151, fetched)
        pinned = [number for number, where in fetched.items() if 'pins.json' in where]
        self.assertGreaterEqual(len(pinned), 15)

    def test_a_list_that_contradicts_itself_is_refused(self):
        good = small_listing()
        self.assertEqual(release_cleanup.load_listing(write_listing(self, good))['delete'][0]['id'], 3)
        cases = []
        both = copy.deepcopy(good); both['delete'].append({'id': 2, 'tag': 'coh-atlas-gameplay-v9.0.9', 'assets': 1, 'bytes': 1}); cases.append(both)
        tag = copy.deepcopy(good); tag['delete'].append({'id': 9, 'tag': 'coh-atlas-gameplay-v9.0.2', 'assets': 1, 'bytes': 1}); cases.append(tag)
        kind = copy.deepcopy(good); kind['delete'].append({'id': 9, 'tag': 'coh-assets-v1.0.0', 'assets': 1, 'bytes': 1}); cases.append(kind)
        kind = copy.deepcopy(good); kind['delete'].append({'id': 9, 'tag': 'pipeline-inputs-v1x', 'assets': 1, 'bytes': 1}); cases.append(kind)
        size = copy.deepcopy(good); del size['delete'][0]['bytes']; cases.append(size)
        why = copy.deepcopy(good); why['keep'][1]['why'] = ' '; cases.append(why)
        needed = copy.deepcopy(good); needed['delete_files'][0]['asset_id'] = 10; cases.append(needed)
        outside = copy.deepcopy(good); outside['delete_files'][0]['release_id'] = 3; cases.append(outside)
        other = copy.deepcopy(good); other['format'] = 2; cases.append(other)
        empty = copy.deepcopy(good); empty['keep'] = []; cases.append(empty)
        held = copy.deepcopy(good); held['keep'][0]['must_hold'] = 10; cases.append(held)
        for case in cases:
            with self.assertRaises(release_cleanup.CleanupError):
                release_cleanup.load_listing(write_listing(self, case))


class ThePlan(unittest.TestCase):
    def plan(self, live=None, listing=None, fetched=None):
        return release_cleanup.make_plan(listing or small_listing(), small_live() if live is None else live,
                                         FETCHED if fetched is None else fetched)

    def test_as_surveyed_the_listed_releases_go_and_the_rest_stays(self):
        plan = self.plan()
        self.assertEqual([item['release']['tag'] for item in plan['delete']],
                         ['coh-atlas-gameplay-v9.0.0', 'coh-atlas-gameplay-v9.0.1', 'coh-navigation-maps-v1.0.0'])
        self.assertEqual([item['release']['tag'] for item in plan['keep']], ['pipeline-inputs-v1', 'coh-atlas-gameplay-v9.0.2'])
        self.assertEqual((plan['problems'], plan['changed'], plan['gone'], plan['unlisted']), ([], [], [], []))
        self.assertEqual((plan['bytes'], plan['file_bytes'], plan['kept_bytes']), (90, 20, 40))
        self.assertEqual([item['entry']['name'] for item in plan['files']], ['file-1'])
        self.assertEqual([item['release']['tag'] for item in plan['labels']], ['pipeline-inputs-v1'])
        self.assertEqual(release_cleanup.confirmation(plan), 'delete 3 releases')

    def test_a_release_published_after_the_survey_is_left_alone(self):
        plan = self.plan(small_live() + [release(6, 'coh-atlas-gameplay-v9.0.3'), release(7, 'something-else')])
        self.assertEqual([r['tag'] for r in plan['unlisted']], ['coh-atlas-gameplay-v9.0.3', 'something-else'])
        self.assertEqual(len(plan['delete']), 3)
        text = '\n'.join(release_cleanup.describe(plan, False))
        self.assertIn('LEFT ALONE, not in the list: coh-atlas-gameplay-v9.0.3', text)

    def test_a_listed_release_that_changed_is_left_alone(self):
        live = small_live()
        live[2] = release(3, 'coh-atlas-gameplay-v9.0.0', sizes=(10, 21))            # other bytes
        live[3] = release(4, 'coh-atlas-gameplay-v9.0.1', sizes=(10, 10, 10))        # other file count, same bytes
        live[4] = release(5, 'coh-navigation-maps-v1.0.0-renamed')                   # other tag
        plan = self.plan(live)
        self.assertEqual(plan['delete'], [])
        self.assertEqual([item['entry']['id'] for item in plan['changed']], [3, 4, 5])
        self.assertEqual(plan['problems'], [])
        live = small_live(); live[2] = release(3, 'coh-atlas-gameplay-v9.0.0', draft=True)
        self.assertEqual([item['entry']['id'] for item in self.plan(live)['changed']], [3])

    def test_a_listed_release_that_is_gone_is_only_reported(self):
        plan = self.plan([r for r in small_live() if r['id'] != 4])
        self.assertEqual([entry['id'] for entry in plan['gone']], [4])
        self.assertEqual(len(plan['delete']), 2)
        self.assertEqual(plan['problems'], [])

    def test_a_missing_release_to_keep_is_a_problem(self):
        plan = self.plan([r for r in small_live() if r['id'] != 2], fetched={10: 'pins.json'})
        self.assertEqual(len(plan['problems']), 1)
        self.assertIn('coh-atlas-gameplay-v9.0.2', plan['problems'][0])
        live = small_live(); live[1] = release(2, 'another-tag')
        self.assertEqual(len(self.plan(live)['problems']), 1)

    def test_a_release_to_keep_without_its_file_is_a_problem(self):
        live = small_live(); live[0] = release(1, 'pipeline-inputs-v1', first_file=500)
        problems = self.plan(live)['problems']
        self.assertTrue(any('no longer holds file 10' in p for p in problems), problems)
        self.assertTrue(any('File 10' in p and 'is in no release' in p for p in problems), problems)

    def test_a_file_the_build_fetches_protects_its_release_whatever_the_list_says(self):
        plan = self.plan(fetched={10: 'pins.json', 40: 'armport-build.yml'})     # file 40 is in release 4, listed for deletion
        self.assertEqual([item['release']['id'] for item in plan['delete']], [3, 5])
        self.assertEqual(len(plan['problems']), 1)
        self.assertIn('coh-atlas-gameplay-v9.0.1 is listed for deletion and holds file 40', plan['problems'][0])

    def test_a_fetched_file_that_is_nowhere_is_a_problem(self):
        problems = self.plan(fetched={10: 'pins.json', 777: 'armport-thor-apk.yml'})['problems']
        self.assertEqual(problems, ['File 777, fetched by armport-thor-apk.yml, is in no release'])

    def test_the_single_file_goes_only_as_surveyed(self):
        live = small_live(); live[0] = release(1, 'pipeline-inputs-v1', sizes=(10, 21))
        plan = self.plan(live)
        self.assertEqual((plan['files'], len(plan['files_left'])), ([], 1))
        listing = small_listing(); listing['delete_files'][0]['name'] = 'other-name'
        self.assertEqual(len(self.plan(listing=listing)['files_left']), 1)
        live = small_live(); live[0] = release(1, 'pipeline-inputs-v1', sizes=(10,))
        self.assertEqual(self.plan(live)['files_left'][0]['reason'], 'it is gone already')
        self.assertEqual(len(self.plan(fetched={10: 'pins.json', 11: 'a workflow'})['files_left']), 1)

    def test_a_draft_that_shows_its_placeholder_is_a_repair_not_a_missing_release(self):
        plan = self.plan(draft_live(PLACEHOLDER), listing=draft_listing())
        self.assertEqual(plan['problems'], [])
        self.assertEqual([(item['entry']['tag'], item['release']['tag']) for item in plan['retag']],
                         [('reference-assets-2026-09-25', PLACEHOLDER)])
        self.assertEqual(len(plan['keep']), 2)
        self.assertIn('REPAIR: the draft reference-assets-2026-09-25 shows the placeholder %s' % PLACEHOLDER,
                      '\n'.join(release_cleanup.describe(plan, False)))
        self.assertEqual(self.plan(draft_live(), listing=draft_listing())['retag'], [])
        # Only a draft, listed as a draft, under a placeholder: anything else with another tag is still a problem.
        published = small_live(); published[0] = release(1, PLACEHOLDER)
        for plan in (self.plan(published, listing=draft_listing()),                        # not a draft any more
                     self.plan(draft_live('some-other-name'), listing=draft_listing()),    # no placeholder
                     self.plan(draft_live(PLACEHOLDER))):                                  # the list does not call it a draft
            self.assertEqual(plan['retag'], [])
            self.assertEqual(len(plan['problems']), 1, plan['problems'])
            self.assertIn('is missing or has another tag', plan['problems'][0])
            self.assertEqual(len(plan['keep']), 1)

    def test_a_label_is_written_once(self):
        live = small_live(); live[0] = release(1, 'pipeline-inputs-v1', body='> **%s** the inputs\n\nold text' % release_cleanup.LABEL)
        self.assertEqual(self.plan(live)['labels'], [])

    def test_the_live_snapshot_of_the_survey_gives_the_reviewed_numbers(self):
        listing = release_cleanup.load_listing()
        live = [release(entry['id'], entry['tag'], sizes=[0] * (entry['assets'] - 1) + [entry['bytes']],
                        first_file=1000000 + index * 100) for index, entry in enumerate(listing['delete'])]
        for index, entry in enumerate(listing['keep']):
            row = release(entry['id'], entry['tag'], sizes=[0] * (entry['assets'] - 1) + [entry['bytes']],
                          draft=entry.get('draft', False), first_file=5000000 + index * 100)
            for offset, number in enumerate(entry.get('must_hold', [])):
                row['assets'][offset]['id'] = number
            live.append(row)
        fetched = {number: 'the build' for entry in listing['keep'] for number in entry.get('must_hold', [])}
        plan = release_cleanup.make_plan(listing, live, fetched)
        self.assertEqual((len(plan['delete']), len(plan['keep']), plan['problems'], plan['unlisted'], plan['changed']), (122, 7, [], [], []))
        self.assertEqual(plan['bytes'], 50622051850)
        self.assertEqual(release_cleanup.confirmation(plan), 'delete 122 releases')
        lines = release_cleanup.describe(plan, False)
        self.assertEqual(len([line for line in lines if line.startswith('  delete  ')]), 122)
        self.assertEqual(len([line for line in lines if line.startswith('  keep    ')]), 7)
        self.assertIn('Git tags are not deleted.', lines)


class FakeApi:
    """The API as a list of releases; records every request."""

    def __init__(self, live, fail_delete=None, lag=0, busy=None):
        self.live, self.calls, self.fail_delete, self.lag, self.bodies = list(live), [], fail_delete, lag, {}
        self.busy = dict(busy or {})                 # {(method, path): [answers given before the request is carried out]}
        self.patches = []

    def __call__(self, method, url, token, body=None):
        path = url.split('/repos/owner/repo/', 1)[1]
        self.calls.append((method, path))
        if self.busy.get((method, path)):
            return self.busy[(method, path)].pop(0)
        if method == 'GET':
            match = re.fullmatch(r'releases\?per_page=(\d+)&page=(\d+)', path)
            size, page = int(match.group(1)), int(match.group(2))
            rows = [{'id': r['id'], 'tag_name': r['tag'], 'name': r['name'], 'draft': r['draft'], 'body': r['body'],
                     'assets': [dict(asset) for asset in r['assets']]} for r in self.live]
            if self.lag:
                self.lag -= 1
                rows = rows + getattr(self, 'ghosts', [])
            return 200, rows[(page - 1) * size:page * size]
        if method == 'DELETE' and path.startswith('releases/assets/'):
            number = int(path.rsplit('/', 1)[1])
            for r in self.live:
                r['assets'] = [asset for asset in r['assets'] if asset['id'] != number]
            return 204, None
        if method == 'DELETE':
            number = int(path.rsplit('/', 1)[1])
            if number == self.fail_delete:
                return 403, None
            self.live = [r for r in self.live if r['id'] != number]
            return 204, None
        if method == 'PATCH':
            number = int(path.rsplit('/', 1)[1])
            self.patches.append((number, dict(body)))
            for r in self.live:
                if r['id'] == number:
                    if 'body' in body:
                        r['body'] = self.bodies[number] = body['body']
                    if 'draft' in body:
                        r['draft'] = body['draft']
                    if 'tag_name' in body:
                        r['tag'] = body['tag_name']
                    elif r['draft']:
                        r['tag'] = PLACEHOLDER          # what GitHub did to the draft on 2026-12-25
            return 200, {}
        raise AssertionError(method)


class TheRequests(unittest.TestCase):
    def test_a_dry_run_sends_get_only(self):
        fake = FakeApi(small_live())
        api = release_cleanup.GitHub('owner/repo', 'token', transport=fake)
        plan = release_cleanup.make_plan(small_listing(), api.releases(), FETCHED)
        self.assertEqual(len(plan['delete']), 3)
        renamed = release(1, PLACEHOLDER, draft=True)
        for call in (lambda: api.delete_release(3), lambda: api.delete_file(11), lambda: api.set_body(small_live()[0], 'x'),
                     lambda: api.set_tag(renamed, 'reference-assets-2026-09-25')):
            with self.assertRaises(release_cleanup.CleanupError):
                call()
        self.assertEqual({method for method, path in fake.calls}, {'GET'})
        self.assertEqual(len(fake.live), 5)

    def test_every_page_is_read(self):
        many = [release(100 + index, 'coh-atlas-gameplay-v1.0.%d' % index) for index in range(229)]
        fake = FakeApi(many)
        rows = release_cleanup.GitHub('owner/repo', 'token', transport=fake).releases()
        self.assertEqual(len(rows), 229)
        self.assertEqual([path for method, path in fake.calls],
                         ['releases?per_page=100&page=1', 'releases?per_page=100&page=2', 'releases?per_page=100&page=3'])
        exact = FakeApi(many[:200])
        self.assertEqual(len(release_cleanup.GitHub('owner/repo', 'token', transport=exact).releases()), 200)
        self.assertEqual(len(exact.calls), 3)

    def test_a_refused_listing_is_an_error_not_an_empty_plan(self):
        api = release_cleanup.GitHub('owner/repo', 'token', transport=lambda method, url, token, body=None: (403, None))
        with self.assertRaises(release_cleanup.CleanupError):
            api.releases()
        with self.assertRaises(release_cleanup.CleanupError):
            release_cleanup.GitHub('owner/repo', '')

    def apply(self, fake, confirm, listing=None, fetched=None):
        self.pauses = []
        api = release_cleanup.GitHub('owner/repo', 'token', writes=True, transport=fake, pause=self.pauses.append)
        lines = []
        result = release_cleanup.carry_out(api, listing or small_listing(), FETCHED if fetched is None else fetched, confirm,
                                           out=lines.append)
        return result, lines

    def test_deleting_needs_the_exact_phrase(self):
        for phrase in ('', 'delete', 'delete 4 releases', 'Delete 3 Releases', 'yes'):
            fake = FakeApi(small_live())
            with self.assertRaises(release_cleanup.CleanupError):
                self.apply(fake, phrase)
            self.assertEqual({method for method, path in fake.calls}, {'GET'}, phrase)
            self.assertEqual(len(fake.live), 5)

    def test_with_the_phrase_the_listed_releases_go_and_the_kept_ones_are_checked_again(self):
        fake = FakeApi(small_live() + [release(6, 'coh-atlas-gameplay-v9.0.3')])
        (ok, record), lines = self.apply(fake, 'delete 3 releases')
        self.assertTrue(ok, record)
        self.assertEqual([path for method, path in fake.calls if method == 'DELETE'],
                         ['releases/3', 'releases/4', 'releases/5', 'releases/assets/11'])
        self.assertEqual(sorted(r['id'] for r in fake.live), [1, 2, 6])
        self.assertEqual(record['done']['releases'], ['coh-atlas-gameplay-v9.0.0', 'coh-atlas-gameplay-v9.0.1', 'coh-navigation-maps-v1.0.0'])
        self.assertEqual((record['done']['files'], record['done']['labels'], record['done']['kept_after'], record['done']['problems_after']),
                         (['file-1'], ['pipeline-inputs-v1'], 2, []))
        self.assertTrue(fake.bodies[1].startswith('> **%s** the inputs' % release_cleanup.LABEL))
        self.assertEqual(record['unlisted'], ['coh-atlas-gameplay-v9.0.3'])
        self.assertEqual(self.pauses, [release_cleanup.WRITE_SECONDS] * 5, 'a second after each of the five requests that change something')

    def test_a_label_carries_the_tag_name_so_a_draft_keeps_its_name(self):
        fake = FakeApi(draft_live())
        (ok, record), lines = self.apply(fake, 'delete 3 releases', listing=draft_listing())
        self.assertTrue(ok, record)
        number, change = fake.patches[0]
        self.assertEqual((number, change['tag_name'], change['draft']), (1, 'reference-assets-2026-09-25', True))
        self.assertTrue(change['body'].startswith('> **%s** the inputs' % release_cleanup.LABEL))
        kept = next(r for r in fake.live if r['id'] == 1)
        self.assertEqual((kept['tag'], kept['draft']), ('reference-assets-2026-09-25', True))
        self.assertEqual(record['done']['problems_after'], [])
        # A published release gets its tag name too, and no draft flag.
        fake = FakeApi(small_live())
        self.apply(fake, 'delete 3 releases')
        self.assertEqual(sorted(fake.patches[0][1]), ['body', 'tag_name'])
        self.assertEqual(fake.patches[0][1]['tag_name'], 'pipeline-inputs-v1')

    def repair(self, fake, listing=None):
        self.pauses = []
        api = release_cleanup.GitHub('owner/repo', 'token', writes=True, transport=fake, pause=self.pauses.append)
        lines = []
        return release_cleanup.mend(api, listing or draft_listing(), FETCHED, out=lines.append), lines

    def test_repair_gives_the_draft_its_name_back_and_deletes_nothing(self):
        fake = FakeApi(draft_live(PLACEHOLDER, body='> **%s** the inputs\n\nold' % release_cleanup.LABEL))
        (ok, record), lines = self.repair(fake)
        self.assertTrue(ok, record)
        self.assertEqual(fake.patches, [(1, {'tag_name': 'reference-assets-2026-09-25', 'draft': True})])
        self.assertEqual({method for method, path in fake.calls}, {'GET', 'PATCH'})
        kept = next(r for r in fake.live if r['id'] == 1)
        self.assertEqual((kept['tag'], kept['draft'], kept['body'][:3]), ('reference-assets-2026-09-25', True, '> *'))
        self.assertEqual(len(fake.live), 5, 'the releases still listed for deletion are not touched by a repair')
        self.assertEqual((record['mode'], record['done']['retagged'], record['done']['problems_after'], record['retag']),
                         ('repair', ['reference-assets-2026-09-25'], [], []))
        again = FakeApi(fake.live)
        (ok, record), lines = self.repair(again)
        self.assertTrue(ok)
        self.assertEqual({method for method, path in again.calls}, {'GET'}, 'nothing to repair, nothing written')

    def test_repair_touches_nothing_but_a_draft_under_a_placeholder(self):
        for live in (draft_live('some-other-name'), [release(1, PLACEHOLDER)] + small_live()[1:], small_live()[1:]):
            fake = FakeApi(live)
            (ok, record), lines = self.repair(fake)
            self.assertFalse(ok)
            self.assertEqual({method for method, path in fake.calls}, {'GET'})
            self.assertTrue(record['done']['problems_after'])
        api = release_cleanup.GitHub('owner/repo', 'token', writes=True, transport=FakeApi(small_live()), pause=lambda seconds: None)
        for bad in (release(1, 'reference-assets-2026-09-25', draft=True), release(1, PLACEHOLDER)):
            with self.assertRaises(release_cleanup.CleanupError):
                api.set_tag(bad, 'reference-assets-2026-09-25')

    def test_a_refused_repair_is_reported(self):
        refused = (403, {'message': 'Resource not accessible by integration', 'retry_after': None})
        fake = FakeApi(draft_live(PLACEHOLDER), busy={('PATCH', 'releases/1'): [refused]})
        (ok, record), lines = self.repair(fake)
        self.assertFalse(ok)
        self.assertEqual(record['done']['failed'], 'tag name of reference-assets-2026-09-25')
        self.assertEqual(record['done']['problems_after'], ['reference-assets-2026-09-25 still shows a placeholder'])

    def test_an_answer_that_says_too_fast_is_waited_out(self):
        slow = (403, {'message': 'You have exceeded a secondary rate limit. Please wait.', 'retry_after': 7})
        fake = FakeApi(small_live(), busy={('DELETE', 'releases/4'): [slow]})
        (ok, record), lines = self.apply(fake, 'delete 3 releases')
        self.assertTrue(ok, record)
        self.assertEqual([path for method, path in fake.calls if method == 'DELETE'],
                         ['releases/3', 'releases/4', 'releases/4', 'releases/5', 'releases/assets/11'])
        self.assertEqual(self.pauses, [1, 1, 7, 1, 1, 1, 1])
        self.assertEqual(sorted(r['id'] for r in fake.live), [1, 2])
        self.assertEqual(release_cleanup.busy_seconds(429, {'message': '', 'retry_after': 4000}), release_cleanup.BUSY_SECONDS_MOST)
        self.assertEqual(release_cleanup.busy_seconds(403, {'message': 'API rate limit exceeded', 'retry_after': None}), release_cleanup.BUSY_SECONDS)
        for status, answer in ((403, None), (403, {'message': 'Resource not accessible by integration', 'retry_after': None}),
                               (404, {'message': 'Not Found', 'retry_after': 5}), (500, {'message': 'rate limit', 'retry_after': None})):
            self.assertIsNone(release_cleanup.busy_seconds(status, answer))

    def test_too_fast_three_times_stops_the_run(self):
        slow = (429, {'message': '', 'retry_after': 2})
        fake = FakeApi(small_live(), busy={('DELETE', 'releases/4'): [slow] * release_cleanup.BUSY_TRIES})
        (ok, record), lines = self.apply(fake, 'delete 3 releases')
        self.assertFalse(ok)
        self.assertEqual(record['done']['failed'], 'release coh-atlas-gameplay-v9.0.1')
        self.assertEqual([path for method, path in fake.calls if method != 'GET'], ['releases/3'] + ['releases/4'] * release_cleanup.BUSY_TRIES)
        self.assertEqual(sorted(r['id'] for r in fake.live), [1, 2, 4, 5])
        self.assertEqual(self.pauses, [1, 1, 2, 1, 2, 1])

    def test_a_plain_refusal_is_not_tried_again(self):
        refused = (403, {'message': 'Resource not accessible by integration', 'retry_after': None})
        fake = FakeApi(small_live(), busy={('DELETE', 'releases/3'): [refused]})
        (ok, record), lines = self.apply(fake, 'delete 3 releases')
        self.assertFalse(ok)
        self.assertEqual([path for method, path in fake.calls if method != 'GET'], ['releases/3'])
        self.assertEqual(len(fake.live), 5)

    def test_a_problem_blocks_every_deletion(self):
        fake = FakeApi([r for r in small_live() if r['id'] != 2])
        with self.assertRaises(release_cleanup.CleanupError):
            self.apply(fake, 'delete 3 releases')
        self.assertEqual({method for method, path in fake.calls}, {'GET'})
        fake = FakeApi(small_live())
        with self.assertRaises(release_cleanup.CleanupError):
            self.apply(fake, 'delete 3 releases', fetched={10: 'pins.json', 999: 'a workflow'})
        self.assertEqual(len(fake.live), 5)

    def test_the_first_refused_deletion_stops_the_run(self):
        fake = FakeApi(small_live(), fail_delete=4)
        (ok, record), lines = self.apply(fake, 'delete 3 releases')
        self.assertFalse(ok)
        self.assertEqual(record['done']['failed'], 'release coh-atlas-gameplay-v9.0.1')
        self.assertEqual(record['done']['releases'], ['coh-atlas-gameplay-v9.0.0'])
        self.assertEqual([path for method, path in fake.calls if method != 'GET'], ['releases/3', 'releases/4'])
        self.assertEqual(sorted(r['id'] for r in fake.live), [1, 2, 4, 5])
        self.assertEqual(record['done']['kept_after'], 2)

    def test_a_listing_that_lags_behind_is_read_again(self):
        fake = FakeApi(small_live())
        fake.ghosts = [{'id': 3, 'tag_name': 'coh-atlas-gameplay-v9.0.0', 'name': '', 'draft': False, 'body': '', 'assets': []}]
        pauses = []
        api = release_cleanup.GitHub('owner/repo', 'token', writes=True, transport=fake, pause=pauses.append)
        original = fake.__call__

        def lagging(method, url, token, body=None):
            if method == 'DELETE' and url.endswith('releases/5'):
                fake.lag = 2                                   # the two listings after the last deletion still show release 3
            return original(method, url, token, body)
        api.transport = lagging
        ok, record = release_cleanup.carry_out(api, small_listing(), FETCHED, 'delete 3 releases', out=lambda line: None)
        self.assertTrue(ok, record)
        self.assertEqual(pauses, [release_cleanup.WRITE_SECONDS] * 5 + [release_cleanup.LOOK_SECONDS] * 2)

    def test_the_command_line_plans_from_a_file_without_a_token(self):
        folder = scratch(self)
        listing = release_cleanup.load_listing()
        rows = []
        for index, entry in enumerate(listing['keep'] + listing['delete']):
            assets = [{'id': 9000000 + index * 100 + n, 'name': 'f%d' % n, 'size': entry['bytes'] if n == 0 else 0} for n in range(entry['assets'])]
            rows.append({'id': entry['id'], 'tag': entry['tag'], 'name': '', 'draft': entry.get('draft', False), 'assets': assets})
        fetched = release_cleanup.fetched_by_id()
        spare = iter(sorted(fetched))
        for row in rows[:1]:
            row['assets'] += [{'id': number, 'name': 'needed-%d' % number, 'size': 0} for number in spare]
        (folder / 'live.jsonl').write_text('\n'.join(json.dumps(row) for row in rows) + '\n', encoding='utf-8')
        saved = {name: os.environ.pop(name, None) for name in ('GH_TOKEN', 'GITHUB_TOKEN', 'GITHUB_STEP_SUMMARY')}
        self.addCleanup(lambda: [os.environ.__setitem__(name, value) for name, value in saved.items() if value is not None])
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            status = release_cleanup.main(['plan', '--repository', 'Russianranger/coh-android', '--live', str(folder / 'live.jsonl')])
            refused = release_cleanup.main(['apply', '--repository', 'Russianranger/coh-android', '--confirm', 'delete 122 releases'])
            other = release_cleanup.main(['plan', '--repository', 'someone/else', '--live', str(folder / 'live.jsonl')])
        text = out.getvalue()
        # In this made-up listing the donor and the draft do not hold their own files, so the plan names two problems (status 1).
        self.assertIn('would delete 122 releases', text)
        self.assertIn('"mode": "dry-run"', text)
        self.assertEqual((status, refused, other), (1, 2, 2))


class TheWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding='utf-8')

    def test_it_starts_by_dispatch_only_and_dry(self):
        head = self.text.split('\npermissions:', 1)[0]
        triggers = re.findall(r'(?m)^  ([a-z_]+):', head.split('\non:\n', 1)[1])
        self.assertEqual(triggers, ['workflow_dispatch'])
        self.assertIn('        options: [dry-run, delete, repair]\n        default: dry-run\n', head)
        for word in ('push:', 'pull_request', 'schedule:', 'workflow_run'):
            self.assertNotIn(word, self.text)

    def test_the_dry_run_plans_and_only_delete_mode_applies(self):
        steps = self.text.split('\n      - ')
        plan = next(step for step in steps if 'release_cleanup.py plan' in step)
        apply_step = next(step for step in steps if 'release_cleanup.py apply' in step)
        self.assertIn("if: inputs.mode != 'delete' && inputs.mode != 'repair'\n", plan)
        self.assertIn("if: inputs.mode == 'delete'\n", apply_step)
        repair = next(step for step in steps if 'release_cleanup.py repair' in step)
        self.assertIn("if: inputs.mode == 'repair'\n", repair)
        self.assertEqual(self.text.count('release_cleanup.py repair'), 1)
        self.assertIn('CONFIRM: ${{ inputs.confirm }}\n', apply_step)
        self.assertIn('apply --confirm "$CONFIRM"', apply_step)
        self.assertNotIn('${{ inputs', apply_step.split('run:', 1)[1], 'an input reaches the shell only through the environment')
        self.assertEqual(self.text.count('release_cleanup.py apply'), 1)
        guard = next(step for step in steps if 'default branch only' in step.split('\n', 1)[0])
        self.assertIn("if: (inputs.mode == 'delete' || inputs.mode == 'repair') && github.ref != "
                      "format('refs/heads/{0}', github.event.repository.default_branch)", guard)
        self.assertIn('exit 1', guard)
        self.assertLess(self.text.index(guard), self.text.index(apply_step))
        self.assertLess(self.text.index(guard), self.text.index(repair))

    def test_the_tests_run_before_any_request_and_the_checkout_has_what_they_read(self):
        self.assertLess(self.text.index("-p 'test_release_cleanup.py'"), self.text.index('release_cleanup.py plan'))
        for path in ('/tools/release_cleanup.py', '/armport/housekeeping/', '/armport/ci-inputs/', '/armport/app/build_thor_apk.py',
                     '/armport/tests/test_release_cleanup.py', '/.github/workflows/',
                     '/android/app/src/main/java/io/github/russianranger/cohdiagnostic/AssetPackStore.java'):
            self.assertIn('            %s\n' % path, self.text)
        self.assertIn('persist-credentials: false', self.text)
        self.assertIn('\npermissions:\n  contents: read\n', self.text)
        self.assertEqual(self.text.count('contents: write'), 1)
        self.assertIn('  group: armport-release-cleanup\n  cancel-in-progress: false\n', self.text)


if __name__ == '__main__':
    unittest.main()
