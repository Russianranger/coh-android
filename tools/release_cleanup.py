#!/usr/bin/env python3
"""Old releases removed from a fixed, reviewed list.

On 2026-12-25 the repository had 129 releases with 67 GB of files: 120 APKs since
October, three navigation map packs, three builds of the frozen native track, the
asset pack, the pipeline inputs and a draft. The owner asked for a cleanup ("want
to clean up my releases since I have a lot of them") and for a dry run first.

Seven stay. Five of them look like leftovers and are not, because the build takes
files from them: the APK of 0.13.36 that every later APK is built on top of, the
pipeline inputs, the draft with the reviewed game data, the asset pack and the
current navigation map pack.

`armport/housekeeping/release-cleanup.json` is the reviewed list: each release to
delete with its id, tag, file count and bytes as surveyed, and the seven to keep.

  plan    the live releases and the list -> what `apply` would do; sends GET only
  apply   deletes the listed releases that are still as surveyed; needs
          --confirm "delete N releases", the phrase `plan` printed
  repair  gives a draft to keep its tag name back (see below); deletes nothing

Nothing outside the list is touched. A release published after the survey is
reported as unlisted and left alone. A listed release whose tag, file count or
size differs from the survey is reported and left alone. A release holding a file
the build fetches by id (pins.json, the APK builder's donor, a workflow's
--release-asset-id) is never deleted, whatever the list says, and `apply` does
nothing at all while a release to keep, or such a file, is missing.
Git tags are not deleted: a tag is the only link from a version number to its source.

Each request that changes something is followed by a second's rest, as GitHub asks
of a client that changes many things. An answer that says the client is too fast is
waited out, three times at the most; any other refusal stops the run at once, and
what was not deleted simply stays for a later run.

The first real run (51858183146, 2026-12-25) deleted the 122 releases and the one
file, and then wrote the "in use" label into the five releases the build or the
app needs. One of them is a draft, and a request that carries only the new text
makes GitHub replace a draft's tag name with its placeholder ("untagged-..."). The
draft, its file and the file's id were untouched (the build fetches by id), but the
run rightly ended red: a release to keep had another tag. Since then a label
carries the release's own tag name, and the draft flag of a draft, and `repair`
puts the listed name back on a draft that shows its placeholder.

Only the Python standard library.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
LISTING = ROOT / 'armport' / 'housekeeping' / 'release-cleanup.json'
PINS = ROOT / 'armport' / 'ci-inputs' / 'pins.json'
APK_BUILDER = ROOT / 'armport' / 'app' / 'build_thor_apk.py'
WORKFLOWS = ROOT / '.github' / 'workflows'
API = 'https://api.github.com'
PAGE = 100
PAGES = 50
LOOKS = 4
LOOK_SECONDS = 5
# GitHub asks for at least a second between requests that change something, and answers 403 or 429
# with a wait when a client is too fast; such an answer is waited out a few times, any other is final.
WRITE_SECONDS = 1
BUSY_TRIES = 3
BUSY_SECONDS = 60
BUSY_SECONDS_MOST = 300
REPOSITORY = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}')
TAG = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}')
# The only kinds of release the list may ask to delete.
DELETABLE = (
    re.compile(r'coh-atlas-gameplay-v\d+\.\d+\.\d+'),
    re.compile(r'coh-navigation-maps-v\d+\.\d+\.\d+'),
    re.compile(r'coh-native-combined-v\d[A-Za-z0-9._-]*'),
)
# How a workflow or the APK builder names a release file it fetches by id.
FETCHED_BY_ID = (
    re.compile(r'--release-asset-id[ =](\d+)'),
    re.compile(r'releases/assets/(\d+)'),
    re.compile(r'''ASSET_ID\s*[:=]\s*['"]?(\d+)'''),
)
LABEL = 'In use, do not delete.'
# What GitHub calls a draft whose tag name it has dropped.
UNTAGGED = re.compile(r'untagged-[0-9a-f]{6,40}')
KEEP_KEYS = {'id', 'tag', 'assets', 'bytes', 'why', 'draft', 'must_hold', 'label'}
DELETE_KEYS = {'id', 'tag', 'assets', 'bytes'}
FILE_KEYS = {'release_id', 'asset_id', 'name', 'bytes', 'why'}


class CleanupError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise CleanupError(message)


def whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def load_listing(path=None):
    """The reviewed list, refused unless it is whole and cannot contradict itself."""
    try:
        document = json.loads(Path(path or LISTING).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise CleanupError('The cleanup list cannot be read: %s' % error)
    require(isinstance(document, dict) and document.get('format') == 1, 'The cleanup list has another format')
    require(isinstance(document.get('repository'), str) and REPOSITORY.fullmatch(document['repository']),
            'The cleanup list names no repository')
    keep, delete, files = document.get('keep'), document.get('delete'), document.get('delete_files', [])
    require(isinstance(keep, list) and keep and isinstance(delete, list) and isinstance(files, list),
            'The cleanup list lacks its keep or delete entries')
    for entry in keep:
        require(isinstance(entry, dict) and set(entry) <= KEEP_KEYS and {'id', 'tag', 'why'} <= set(entry),
                'A release to keep is written another way')
        require(isinstance(entry['why'], str) and entry['why'].strip(), 'A release to keep gives no reason')
        require(isinstance(entry.get('must_hold', []), list) and all(whole(a) and a > 0 for a in entry.get('must_hold', [])),
                'A release to keep names a file another way')
        require(isinstance(entry.get('label', False), bool) and isinstance(entry.get('draft', False), bool),
                'A release to keep is written another way')
    for entry in delete:
        require(isinstance(entry, dict) and set(entry) == DELETE_KEYS, 'A release to delete is written another way')
        require(whole(entry['assets']) and entry['assets'] >= 0 and whole(entry['bytes']) and entry['bytes'] >= 0,
                'A release to delete has no surveyed size')
    for entry in keep + delete:
        require(whole(entry['id']) and entry['id'] > 0 and isinstance(entry['tag'], str) and TAG.fullmatch(entry['tag']),
                'A listed release has no id or tag')
    ids = [entry['id'] for entry in keep + delete]
    tags = [entry['tag'] for entry in keep + delete]
    require(len(set(ids)) == len(ids) and len(set(tags)) == len(tags), 'A release is listed twice')
    for entry in delete:
        require(any(kind.fullmatch(entry['tag']) for kind in DELETABLE),
                'The list asks to delete a release of another kind: %s' % entry['tag'])
    kept = {entry['id']: entry for entry in keep}
    seen = set()
    for entry in files:
        require(isinstance(entry, dict) and set(entry) == FILE_KEYS and whole(entry['release_id']) and whole(entry['asset_id'])
                and whole(entry['bytes']) and isinstance(entry['name'], str) and entry['name']
                and isinstance(entry['why'], str) and entry['why'].strip(), 'A file to delete is written another way')
        require(entry['release_id'] in kept, 'A file to delete is not in a release that stays')
        require(entry['asset_id'] not in kept[entry['release_id']].get('must_hold', []) and entry['asset_id'] not in seen,
                'A file to delete is one the build needs, or is listed twice')
        seen.add(entry['asset_id'])
    return document


def fetched_by_id(root=None):
    """Release file ids the build fetches: {id: where it is named}. Every source must be there."""
    root = Path(root) if root else ROOT
    pins, builder, workflows = root / PINS.relative_to(ROOT), root / APK_BUILDER.relative_to(ROOT), root / WORKFLOWS.relative_to(ROOT)
    found = {}
    try:
        document = json.loads(pins.read_text(encoding='utf-8'))
        for row in document['inputs']:
            for part in row['parts']:
                require(whole(part['asset_id']) and part['asset_id'] > 0, 'pins.json names a file another way')
                found.setdefault(part['asset_id'], 'armport/ci-inputs/pins.json (%s of run %s)' % (row['artifact'], row['run_id']))
        texts = [(builder, builder.read_text(encoding='utf-8'))]
        names = sorted(path for path in workflows.iterdir() if path.suffix in ('.yml', '.yaml'))
        require(names, 'No workflow was found')
        texts += [(path, path.read_text(encoding='utf-8')) for path in names]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise CleanupError('What the build fetches cannot be read: %r' % error)
    require(found, 'pins.json names no release file')
    for path, text in texts:
        for pattern in FETCHED_BY_ID:
            for number in pattern.findall(text):
                found.setdefault(int(number), str(path.relative_to(root)))
    return found


def live_release(row):
    """One release as the API lists it, reduced to what the plan compares."""
    require(isinstance(row, dict) and whole(row.get('id')) and isinstance(row.get('assets'), list),
            'The API listed a release another way')
    tag = row.get('tag_name', row.get('tag'))
    require(isinstance(tag, str) and tag, 'The API listed a release without a tag')
    assets = []
    for asset in row['assets']:
        require(isinstance(asset, dict) and whole(asset.get('id')) and whole(asset.get('size')) and isinstance(asset.get('name'), str),
                'The API listed a release file another way')
        assets.append({'id': asset['id'], 'name': asset['name'], 'size': asset['size']})
    return {'id': row['id'], 'tag': tag, 'name': row.get('name') or '', 'draft': bool(row.get('draft')),
            'body': row.get('body') or '', 'assets': assets, 'bytes': sum(asset['size'] for asset in assets)}


def make_plan(listing, live, fetched):
    """What a cleanup would do with the releases as they are now. Pure: no network, no clock."""
    by_id = {}
    for release in live:
        require(release['id'] not in by_id, 'The API listed a release twice')
        by_id[release['id']] = release
    holder = {asset['id']: release for release in live for asset in release['assets']}
    plan = {'keep': [], 'delete': [], 'changed': [], 'gone': [], 'unlisted': [], 'files': [], 'files_left': [],
            'labels': [], 'retag': [], 'problems': []}
    listed = set()
    for entry in listing['keep']:
        listed.add(entry['id'])
        release = by_id.get(entry['id'])
        if release is not None and release['tag'] != entry['tag'] and entry.get('draft') and release['draft'] \
                and UNTAGGED.fullmatch(release['tag']):
            plan['retag'].append({'entry': entry, 'release': release})
        elif release is None or release['tag'] != entry['tag']:
            plan['problems'].append('A release to keep is missing or has another tag: %s' % entry['tag'])
            continue
        missing = [number for number in entry.get('must_hold', []) if number not in {asset['id'] for asset in release['assets']}]
        if missing:
            plan['problems'].append('%s no longer holds file %s' % (entry['tag'], ', '.join(map(str, missing))))
        plan['keep'].append({'entry': entry, 'release': release})
        if entry.get('label') and LABEL not in release['body']:
            plan['labels'].append({'entry': entry, 'release': release})
    for number, where in sorted(fetched.items()):
        if number not in holder:
            plan['problems'].append('File %d, fetched by %s, is in no release' % (number, where))
    for entry in listing['delete']:
        listed.add(entry['id'])
        release = by_id.get(entry['id'])
        if release is None:
            plan['gone'].append(entry)
            continue
        needed = sorted(asset['id'] for asset in release['assets'] if asset['id'] in fetched)
        if needed:
            plan['problems'].append('%s is listed for deletion and holds file %d, fetched by %s'
                                    % (entry['tag'], needed[0], fetched[needed[0]]))
            continue
        reason = None
        if release['tag'] != entry['tag']:
            reason = 'its tag is now %s' % release['tag']
        elif release['draft']:
            reason = 'it is a draft now'
        elif len(release['assets']) != entry['assets'] or release['bytes'] != entry['bytes']:
            reason = 'it has %d files and %d bytes, surveyed %d and %d' % (len(release['assets']), release['bytes'],
                                                                         entry['assets'], entry['bytes'])
        if reason:
            plan['changed'].append({'entry': entry, 'reason': reason})
        else:
            plan['delete'].append({'entry': entry, 'release': release})
    plan['unlisted'] = [release for release in live if release['id'] not in listed]
    for entry in listing.get('delete_files', []):
        release = by_id.get(entry['release_id'])
        asset = next((a for a in release['assets'] if a['id'] == entry['asset_id']), None) if release else None
        if asset is None:
            plan['files_left'].append({'entry': entry, 'reason': 'it is gone already'})
        elif asset['name'] != entry['name'] or asset['size'] != entry['bytes'] or asset['id'] in fetched:
            plan['files_left'].append({'entry': entry, 'reason': 'it is not the file surveyed, or the build fetches it'})
        else:
            plan['files'].append({'entry': entry, 'release': release})
    plan['bytes'] = sum(item['release']['bytes'] for item in plan['delete'])
    plan['file_bytes'] = sum(item['entry']['bytes'] for item in plan['files'])
    plan['kept_bytes'] = sum(item['release']['bytes'] for item in plan['keep']) - plan['file_bytes']
    return plan


def confirmation(plan):
    return 'delete %d releases' % len(plan['delete'])


def megabytes(count):
    return '%.0f MB' % (count / 1e6) if count < 1e9 else '%.2f GB' % (count / 1e9)


def describe(plan, doing):
    """The plan as lines for the log, the releases to delete one per line."""
    will = 'deletes' if doing else 'would delete'
    lines = ['RELEASE CLEANUP: %s %d releases (%s) and %d other file%s (%s); %d releases stay with %s.'
             % (will, len(plan['delete']), megabytes(plan['bytes']), len(plan['files']), '' if len(plan['files']) == 1 else 's',
                megabytes(plan['file_bytes']), len(plan['keep']), megabytes(plan['kept_bytes']))]
    lines.append('Stay:')
    for item in plan['keep']:
        release = item['release']
        lines.append('  keep    %-34s %3d files %10s  %s%s' % (release['tag'], len(release['assets']), megabytes(release['bytes']),
                                                              'draft. ' if release['draft'] else '', item['entry']['why']))
    lines.append('%s:' % ('Deleted in this run' if doing else 'Would be deleted'))
    for item in plan['delete']:
        release = item['release']
        lines.append('  delete  %-34s %3d files %10s' % (release['tag'], len(release['assets']), megabytes(release['bytes'])))
    for item in plan['files']:
        lines.append('  delete the file %s (%s) inside %s: %s' % (item['entry']['name'], megabytes(item['entry']['bytes']),
                                                              item['release']['tag'], item['entry']['why']))
    for item in plan['labels']:
        lines.append('  label   %-34s "%s"' % (item['release']['tag'], LABEL))
    for item in plan['retag']:
        lines.append('  REPAIR: the draft %s shows the placeholder %s as its tag name; mode repair puts the name back'
                     % (item['entry']['tag'], item['release']['tag']))
    for item in plan['changed']:
        lines.append('  LEFT ALONE, listed but changed: %s (%s)' % (item['entry']['tag'], item['reason']))
    for item in plan['files_left']:
        lines.append('  LEFT ALONE, the file %s: %s' % (item['entry']['name'], item['reason']))
    for entry in plan['gone']:
        lines.append('  already gone: %s' % entry['tag'])
    for release in plan['unlisted']:
        lines.append('  LEFT ALONE, not in the list: %s (%d files, %s)' % (release['tag'], len(release['assets']), megabytes(release['bytes'])))
    for problem in plan['problems']:
        lines.append('  PROBLEM: %s' % problem)
    lines.append('Git tags are not deleted.')
    if plan['problems']:
        lines.append('With a problem above, apply deletes nothing.')
    elif not doing and (plan['delete'] or plan['files'] or plan['labels']):
        lines.append('To carry this out: mode delete with the confirmation "%s".' % confirmation(plan))
    elif not doing:
        lines.append('Nothing is left to delete.')
    return lines


def summary(plan, mode, done=None):
    record = {'mode': mode, 'delete': len(plan['delete']), 'delete_bytes': plan['bytes'], 'file_bytes': plan['file_bytes'],
              'keep': len(plan['keep']),
              'kept_bytes': plan['kept_bytes'], 'changed': len(plan['changed']), 'gone': len(plan['gone']),
              'unlisted': [release['tag'] for release in plan['unlisted']], 'files': len(plan['files']),
              'retag': [item['entry']['tag'] for item in plan['retag']],
              'labels': len(plan['labels']), 'problems': plan['problems'], 'confirmation': confirmation(plan)}
    if done is not None:
        record['done'] = done
    return record


def urllib_transport(method, url, token, body=None):
    """One API request -> (status, parsed JSON or None). The only place that talks to the network."""
    data = None if body is None else json.dumps(body).encode('utf-8')
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header('Accept', 'application/vnd.github+json')
    request.add_header('X-GitHub-Api-Version', '2022-11-28')
    request.add_header('Authorization', 'Bearer ' + token)
    if data is not None:
        request.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        answer = {'message': '', 'retry_after': None}
        try:
            answer['message'] = str(json.loads(error.read() or b'{}').get('message') or '')
        except (OSError, ValueError, AttributeError):
            pass
        wait = error.headers.get('Retry-After') if error.headers else None
        if wait and wait.strip().isdigit():
            answer['retry_after'] = int(wait.strip())
        return error.code, answer
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise CleanupError('The API did not answer: %s' % error)


def busy_seconds(status, answer):
    """How long to wait when the API says the client is too fast; None for any other answer."""
    if status not in (403, 429) or not isinstance(answer, dict):
        return None
    wait = answer.get('retry_after')
    if not whole(wait) and 'rate limit' not in str(answer.get('message') or '').lower():
        return None
    return min(max(wait if whole(wait) else BUSY_SECONDS, 1), BUSY_SECONDS_MOST)


class GitHub:
    """The few API calls a cleanup makes. Without `writes` nothing but GET leaves this object."""

    def __init__(self, repository, token, writes=False, transport=urllib_transport, api=API, pause=time.sleep):
        require(isinstance(repository, str) and REPOSITORY.fullmatch(repository), 'No repository was given')
        require(isinstance(token, str) and token, 'No token was given')
        self.repository, self.token, self.writes, self.transport, self.api = repository, token, bool(writes), transport, api.rstrip('/')
        self.pause = pause

    def call(self, method, path, body=None):
        require(method == 'GET' or self.writes, 'A dry run does not write (%s %s)' % (method, path))
        require(method in ('GET', 'DELETE', 'PATCH'), 'The cleanup makes no such request')
        return self.transport(method, '%s/repos/%s/%s' % (self.api, self.repository, path), self.token, body)

    def releases(self):
        rows = []
        for page in range(1, PAGES + 1):
            status, batch = self.call('GET', 'releases?per_page=%d&page=%d' % (PAGE, page))
            require(status == 200 and isinstance(batch, list), 'The releases could not be listed (status %s)' % status)
            rows += [live_release(row) for row in batch]
            if len(batch) < PAGE:
                return rows
        raise CleanupError('The list of releases does not end')

    def write(self, method, path, expected, body=None):
        """One request that changes something, then a second's rest. True when it was done."""
        for attempt in range(BUSY_TRIES):
            status, answer = self.call(method, path, body)
            self.pause(WRITE_SECONDS)
            if status == expected:
                return True
            wait = busy_seconds(status, answer)
            if wait is None or attempt == BUSY_TRIES - 1:
                return False
            self.pause(wait)
        return False

    def delete_release(self, number):
        return self.write('DELETE', 'releases/%d' % number, 204)

    def delete_file(self, number):
        return self.write('DELETE', 'releases/assets/%d' % number, 204)

    def set_body(self, release, body):
        """New notes for a release. Its own tag name goes along, and the draft flag of a draft: a request
        with the text alone makes GitHub replace a draft's tag name with a placeholder."""
        change = {'tag_name': release['tag'], 'body': body}
        if release['draft']:
            change['draft'] = True
        return self.write('PATCH', 'releases/%d' % release['id'], 200, change)

    def set_tag(self, release, tag):
        """The listed tag name back on a draft that shows its placeholder; it stays a draft."""
        require(release['draft'] and UNTAGGED.fullmatch(release['tag']) and TAG.fullmatch(tag),
                'Only a draft that shows its placeholder gets a tag name back')
        return self.write('PATCH', 'releases/%d' % release['id'], 200, {'tag_name': tag, 'draft': True})


def carry_out(api, listing, fetched, confirm, out=print):
    """Delete what the plan names, then look again. Returns (ok, record)."""
    plan = make_plan(listing, api.releases(), fetched)
    for line in describe(plan, True):
        out(line)
    if plan['problems']:
        raise CleanupError('Nothing was deleted: %s' % plan['problems'][0])
    require(isinstance(confirm, str) and confirm.strip() == confirmation(plan),
            'Nothing was deleted: the confirmation must be "%s"' % confirmation(plan))
    done = {'releases': [], 'files': [], 'labels': [], 'failed': None}
    for item in plan['delete']:
        if not api.delete_release(item['release']['id']):
            done['failed'] = 'release %s' % item['release']['tag']
            break
        done['releases'].append(item['release']['tag'])
        out('deleted %s' % item['release']['tag'])
    if done['failed'] is None:
        for item in plan['files']:
            if api.delete_file(item['entry']['asset_id']):
                done['files'].append(item['entry']['name'])
                out('deleted the file %s' % item['entry']['name'])
            else:
                done['failed'] = 'file %s' % item['entry']['name']
                break
    if done['failed'] is None:
        for item in plan['labels']:
            text = '> **%s** %s\n\n%s' % (LABEL, item['entry']['why'], item['release']['body'])
            if api.set_body(item['release'], text.rstrip('\n') + '\n'):
                done['labels'].append(item['release']['tag'])
            else:
                out('The label of %s was not written' % item['release']['tag'])
    # A listing made at once can still show a release deleted a moment ago; look a few times.
    for attempt in range(LOOKS):
        now = api.releases()
        alive = {release['id'] for release in now}
        still = [item['release']['tag'] for item in plan['delete']
                 if item['release']['id'] in alive and item['release']['tag'] in done['releases']]
        if not still or attempt == LOOKS - 1:
            break
        api.pause(LOOK_SECONDS)
    after = make_plan(listing, now, fetched)
    done['kept_after'] = len(after['keep'])
    done['problems_after'] = after['problems'] + ['%s was reported deleted and is still listed' % tag for tag in still]
    ok = done['failed'] is None and not done['problems_after'] and len(after['keep']) == len(listing['keep'])
    return ok, summary(plan, 'delete', done)


def mend(api, listing, fetched, out=print):
    """Give each draft to keep its listed tag name back, then look again. Deletes nothing. Returns (ok, record)."""
    plan = make_plan(listing, api.releases(), fetched)
    for line in describe(plan, False):
        out(line)
    done = {'retagged': [], 'failed': None}
    for item in plan['retag']:
        if api.set_tag(item['release'], item['entry']['tag']):
            done['retagged'].append(item['entry']['tag'])
            out('the draft %s has its tag name back (it showed %s)' % (item['entry']['tag'], item['release']['tag']))
        else:
            done['failed'] = 'tag name of %s' % item['entry']['tag']
            break
    after = make_plan(listing, api.releases(), fetched)
    done['kept_after'] = len(after['keep'])
    done['problems_after'] = after['problems'] + ['%s still shows a placeholder' % item['entry']['tag'] for item in after['retag']]
    ok = done['failed'] is None and not done['problems_after'] and len(after['keep']) == len(listing['keep'])
    return ok, summary(after, 'repair', done)


def annotate(record):
    print('::notice title=ArmPort release cleanup::' + json.dumps(record, sort_keys=True))
    target = os.environ.get('GITHUB_STEP_SUMMARY')
    if target:
        with open(target, 'a', encoding='utf-8') as handle:
            handle.write('### Release cleanup (%s)\n\n```json\n%s\n```\n' % (record['mode'], json.dumps(record, indent=1, sort_keys=True)))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Old releases removed from a fixed, reviewed list')
    parser.add_argument('command', choices=('plan', 'apply', 'repair'))
    parser.add_argument('--list', dest='listing')
    parser.add_argument('--repository', default=os.environ.get('GITHUB_REPOSITORY'))
    parser.add_argument('--confirm', default='')
    parser.add_argument('--live', help='plan only: the live releases from a file of JSON lines, not from the API')
    arguments = parser.parse_args(argv)
    try:
        listing = load_listing(arguments.listing)
        require(arguments.repository == listing['repository'], 'The list is for %s' % listing['repository'])
        fetched = fetched_by_id()
        if arguments.command == 'plan':
            if arguments.live:
                live = [live_release(json.loads(line)) for line in Path(arguments.live).read_text(encoding='utf-8').splitlines() if line.strip()]
            else:
                live = GitHub(arguments.repository, os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or '').releases()
            plan = make_plan(listing, live, fetched)
            for line in describe(plan, False):
                print(line)
            annotate(summary(plan, 'dry-run'))
            return 1 if plan['problems'] else 0
        require(not arguments.live, '%s reads the releases from the API' % arguments.command)
        api = GitHub(arguments.repository, os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or '', writes=True)
        if arguments.command == 'repair':
            ok, record = mend(api, listing, fetched)
        else:
            ok, record = carry_out(api, listing, fetched, arguments.confirm)
        annotate(record)
        return 0 if ok else 1
    except CleanupError as error:
        print('release cleanup: %s' % error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
