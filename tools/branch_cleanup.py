#!/usr/bin/env python3
"""Old branches removed from a fixed, reviewed list.

On 2026-12-25 the repository had 65 branches. One is `main`. Two are the working
branches and stand on the same commit as `main`. 31 hold commits that `main` does
not have: 27 `codex/` experiments, three x86 trials, and `steamos`, another line of
work. The other 31 are wholly contained in `main`: every commit on them is in
`main` already, so each is only a second name for an old point of its history.
The owner asked for a dry run that lists the contained ones before anything goes.

`armport/housekeeping/branch-cleanup.json` is the reviewed list: each branch to
delete with the commit it stood on when it was surveyed, and the branches to keep.

  plan    the live branches and the list -> what `apply` would do; sends GET only
  apply   deletes the listed branches that are still as surveyed; needs
          --confirm "delete N branches", the phrase `plan` printed

A branch is deleted only when all of this holds at the moment of the run: it is in
the list; it still stands on the surveyed commit; GitHub's own comparison says the
default branch lacks none of its commits; it is not protected; no open pull request
starts or ends on it. A listed branch that moved, is protected or has an open pull
request is reported and left alone. A branch that is not in the list is never
touched, whatever it holds. The default branch and the branches to keep are never
deleted, and `apply` does nothing at all while one of them is missing, while the
default branch has another name than the list says, or while the default branch no
longer contains a listed branch that has not moved (its history would have been
rewritten, and then nothing here can be trusted).

Deleting such a branch loses no commit: they all stay in the default branch. Tags,
releases and closed pull requests are not touched. A deleted branch comes back with
    git push origin <commit>:refs/heads/<name>
and the plan prints each commit in full for that.

Each deletion is followed by a second's rest, as GitHub asks of a client that
changes many things. An answer that says the client is too fast is waited out, three
times at the most; any other refusal stops the run at once, and what was not deleted
simply stays for a later run. Just before a branch is deleted its commit is read once
more; one that moved in the meantime is left alone.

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
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
LISTING = ROOT / 'armport' / 'housekeeping' / 'branch-cleanup.json'
API = 'https://api.github.com'
PAGE = 100
PAGES = 20
LOOKS = 4
LOOK_SECONDS = 5
# GitHub asks for at least a second between requests that change something, and answers 403 or 429
# with a wait when a client is too fast; such an answer is waited out a few times, any other is final.
WRITE_SECONDS = 1
BUSY_TRIES = 3
BUSY_SECONDS = 60
BUSY_SECONDS_MOST = 300
REPOSITORY = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,99}){0,5}')
SHA = re.compile(r'[0-9a-f]{40}')
KEEP_KEYS = {'name', 'why'}
DELETE_KEYS = {'name', 'sha', 'what'}


class CleanupError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise CleanupError(message)


def whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def branch_name(value):
    """Whether a value is a branch name of the plain kind this repository uses."""
    return (isinstance(value, str) and bool(NAME.fullmatch(value)) and '..' not in value
            and not value.endswith(('.', '.lock')) and '/.' not in value)


def load_listing(path=None):
    """The reviewed list, refused unless it is whole and cannot contradict itself."""
    try:
        document = json.loads(Path(path or LISTING).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise CleanupError('The cleanup list cannot be read: %s' % error)
    require(isinstance(document, dict) and document.get('format') == 1, 'The cleanup list has another format')
    require(isinstance(document.get('repository'), str) and REPOSITORY.fullmatch(document['repository']),
            'The cleanup list names no repository')
    require(branch_name(document.get('default_branch')), 'The cleanup list names no default branch')
    keep, delete = document.get('keep'), document.get('delete')
    require(isinstance(keep, list) and keep and isinstance(delete, list), 'The cleanup list lacks its keep or delete entries')
    for entry in keep:
        require(isinstance(entry, dict) and set(entry) == KEEP_KEYS and branch_name(entry['name'])
                and isinstance(entry['why'], str) and entry['why'].strip(), 'A branch to keep is written another way')
    for entry in delete:
        require(isinstance(entry, dict) and set(entry) == DELETE_KEYS and branch_name(entry['name'])
                and isinstance(entry['sha'], str) and SHA.fullmatch(entry['sha'])
                and isinstance(entry['what'], str) and entry['what'].strip(), 'A branch to delete is written another way')
    names = [entry['name'] for entry in keep + delete]
    require(len(set(names)) == len(names), 'A branch is listed twice, or both to keep and to delete')
    require(document['default_branch'] in {entry['name'] for entry in keep}, 'The default branch is not among the branches to keep')
    return document


def live_branch(row):
    """One branch as the API lists it, reduced to what the plan compares."""
    require(isinstance(row, dict) and isinstance(row.get('name'), str) and row['name'] and isinstance(row.get('commit'), dict)
            and isinstance(row['commit'].get('sha'), str) and SHA.fullmatch(row['commit']['sha']),
            'The API listed a branch another way')
    return {'name': row['name'], 'sha': row['commit']['sha'], 'protected': bool(row.get('protected'))}


def live_pull(row, repository):
    """One open pull request: its number and the branches of this repository it starts and ends on."""
    require(isinstance(row, dict) and whole(row.get('number')) and isinstance(row.get('head'), dict) and isinstance(row.get('base'), dict)
            and isinstance(row['base'].get('ref'), str) and isinstance(row['head'].get('ref'), str),
            'The API listed a pull request another way')
    head_repository = (row['head'].get('repo') or {}).get('full_name')
    return {'number': row['number'], 'base': row['base']['ref'],
            'head': row['head']['ref'] if head_repository == repository else None}


def checked_live(live):
    """A survey, from the API or from a file, refused unless it has the shape the plan reads."""
    require(isinstance(live, dict) and isinstance(live.get('default'), str) and live['default']
            and isinstance(live.get('branches'), list) and isinstance(live.get('pulls'), list)
            and isinstance(live.get('compare'), dict), 'The survey of the branches is written another way')
    for branch in live['branches']:
        require(isinstance(branch, dict) and isinstance(branch.get('name'), str) and isinstance(branch.get('sha'), str)
                and SHA.fullmatch(branch['sha']) and isinstance(branch.get('protected'), bool), 'The survey lists a branch another way')
    for pull in live['pulls']:
        require(isinstance(pull, dict) and whole(pull.get('number')) and isinstance(pull.get('base'), str)
                and (pull.get('head') is None or isinstance(pull['head'], str)), 'The survey lists a pull request another way')
    for name, state in live['compare'].items():
        require(isinstance(state, dict) and whole(state.get('ahead')) and whole(state.get('behind'))
                and state['ahead'] >= 0 and state['behind'] >= 0 and isinstance(state.get('sha'), str)
                and isinstance(state.get('against'), str), 'The survey compares a branch another way')
    return live


def make_plan(listing, live):
    """What a cleanup would do with the branches as they are now. Pure: no network, no clock."""
    by_name = {}
    for branch in live['branches']:
        require(branch['name'] not in by_name, 'The API listed a branch twice')
        by_name[branch['name']] = branch
    plan = {'default': live['default'], 'default_sha': None, 'keep': [], 'delete': [], 'changed': [], 'gone': [],
            'held': [], 'unlisted': [], 'problems': []}
    if live['default'] != listing['default_branch']:
        plan['problems'].append('The default branch is %s; the list was made for %s' % (live['default'], listing['default_branch']))
    default = by_name.get(live['default'])
    if default is None:
        plan['problems'].append('The default branch %s is not among the branches' % live['default'])
    else:
        plan['default_sha'] = default['sha']
    listed = set()
    for entry in listing['keep']:
        listed.add(entry['name'])
        branch = by_name.get(entry['name'])
        if branch is None:
            plan['problems'].append('A branch to keep is missing: %s' % entry['name'])
        else:
            plan['keep'].append({'entry': entry, 'branch': branch})
    open_on = {}
    for pull in live['pulls']:
        for name in (pull['head'], pull['base']):
            if name:
                open_on.setdefault(name, []).append(pull['number'])
    for entry in listing['delete']:
        listed.add(entry['name'])
        branch = by_name.get(entry['name'])
        if entry['name'] == live['default']:
            plan['problems'].append('The list asks to delete the default branch %s' % entry['name'])
        elif branch is None:
            plan['gone'].append(entry)
        elif branch['sha'] != entry['sha']:
            plan['changed'].append({'entry': entry, 'branch': branch, 'reason': 'it stands on %s now, surveyed on %s'
                                    % (branch['sha'][:9], entry['sha'][:9])})
        else:
            state = live['compare'].get(entry['name'])
            if default is None or state is None or state['sha'] != branch['sha'] or state['against'] != default['sha']:
                plan['problems'].append('%s was not compared with %s as both stand now' % (entry['name'], live['default']))
            elif state['ahead'] != 0:
                plan['problems'].append('%s no longer contains %s: %d of its commits are missing there'
                                        % (live['default'], entry['name'], state['ahead']))
            elif branch['protected']:
                plan['held'].append({'entry': entry, 'branch': branch, 'reason': 'it is protected'})
            elif entry['name'] in open_on:
                plan['held'].append({'entry': entry, 'branch': branch, 'reason': 'pull request %s is open on it'
                                     % ', '.join('#%d' % number for number in sorted(open_on[entry['name']]))})
            else:
                plan['delete'].append({'entry': entry, 'branch': branch, 'behind': state['behind']})
    for branch in live['branches']:
        if branch['name'] not in listed:
            plan['unlisted'].append({'branch': branch, 'state': live['compare'].get(branch['name'])})
    return plan


def confirmation(plan):
    return 'delete %d branches' % len(plan['delete'])


def describe(plan, doing):
    """The plan as lines for the log, the branches to delete one per line with their commit in full."""
    will = 'deletes' if doing else 'would delete'
    lines = ['BRANCH CLEANUP: %s %d branches, each wholly contained in %s (%s); %d other branches stay.'
             % (will, len(plan['delete']), plan['default'], (plan['default_sha'] or 'unknown')[:9],
                len(plan['keep']) + len(plan['unlisted']) + len(plan['changed']) + len(plan['held']))]
    lines.append('Stay, by the list:')
    for item in plan['keep']:
        lines.append('  keep    %-48s %s  %s' % (item['branch']['name'], item['branch']['sha'][:9], item['entry']['why']))
    lines.append('%s:' % ('Deleted in this run' if doing else 'Would be deleted'))
    for item in plan['delete']:
        lines.append('  delete  %-48s %s  %4d behind  %s' % (item['entry']['name'], item['entry']['sha'], item['behind'], item['entry']['what']))
    for item in plan['changed']:
        lines.append('  LEFT ALONE, listed but moved: %s (%s)' % (item['entry']['name'], item['reason']))
    for item in plan['held']:
        lines.append('  LEFT ALONE, listed but %s: %s' % (item['reason'], item['entry']['name']))
    for entry in plan['gone']:
        lines.append('  already gone: %s' % entry['name'])
    lines.append('Stay, because they are not in the list:')
    for item in sorted(plan['unlisted'], key=lambda item: item['branch']['name']):
        state = item['state']
        if state is None:
            words = 'not compared'
        elif state['ahead']:
            words = '%d commit%s of its own, %d behind' % (state['ahead'], '' if state['ahead'] == 1 else 's', state['behind'])
        else:
            words = 'contained, %d behind' % state['behind']
        lines.append('  stays   %-48s %s  %s' % (item['branch']['name'], item['branch']['sha'][:9], words))
    for problem in plan['problems']:
        lines.append('  PROBLEM: %s' % problem)
    lines.append('No commit is lost: each stays in %s. A deleted branch comes back with: git push origin <commit>:refs/heads/<name>'
                 % plan['default'])
    if plan['problems']:
        lines.append('With a problem above, apply deletes nothing.')
    elif not doing and plan['delete']:
        lines.append('To carry this out: mode delete with the confirmation "%s".' % confirmation(plan))
    elif not doing:
        lines.append('Nothing is left to delete.')
    return lines


def summary(plan, mode, done=None):
    record = {'mode': mode, 'delete': len(plan['delete']), 'keep': len(plan['keep']), 'changed': [item['entry']['name'] for item in plan['changed']],
              'held': [item['entry']['name'] for item in plan['held']], 'gone': len(plan['gone']),
              'unlisted': len(plan['unlisted']), 'default': plan['default'], 'default_sha': plan['default_sha'],
              'problems': plan['problems'], 'confirmation': confirmation(plan)}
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


def ref_path(name):
    return 'git/refs/heads/' + urllib.parse.quote(name, safe='/')


class GitHub:
    """The few API calls a cleanup makes. Without `writes` nothing but GET leaves this object,
    and with it nothing but GET and the deletion of a branch named in `deletable`."""

    def __init__(self, repository, token, writes=False, transport=urllib_transport, api=API, pause=time.sleep):
        require(isinstance(repository, str) and REPOSITORY.fullmatch(repository), 'No repository was given')
        require(isinstance(token, str) and token, 'No token was given')
        self.repository, self.token, self.writes, self.transport, self.api = repository, token, bool(writes), transport, api.rstrip('/')
        self.pause = pause
        self.deletable = frozenset()

    def call(self, method, path, body=None):
        require(method == 'GET' or self.writes, 'A dry run does not write (%s %s)' % (method, path))
        require(method in ('GET', 'DELETE') and body is None, 'The cleanup makes no such request')
        require(method == 'GET' or path in {ref_path(name) for name in self.deletable},
                'The cleanup deletes nothing but a branch of its plan (%s)' % path)
        return self.transport(method, '%s/repos/%s%s' % (self.api, self.repository, '/' + path if path else ''), self.token, None)

    def pages(self, path, what):
        rows = []
        for page in range(1, PAGES + 1):
            status, batch = self.call('GET', '%s%sper_page=%d&page=%d' % (path, '&' if '?' in path else '?', PAGE, page))
            require(status == 200 and isinstance(batch, list), 'The %s could not be listed (status %s)' % (what, status))
            rows += batch
            if len(batch) < PAGE:
                return rows
        raise CleanupError('The list of %s does not end' % what)

    def branches(self):
        return [live_branch(row) for row in self.pages('branches', 'branches')]

    def survey(self):
        """The default branch, every branch, the open pull requests, and each branch compared with the default one."""
        status, repository = self.call('GET', '')
        require(status == 200 and isinstance(repository, dict) and isinstance(repository.get('default_branch'), str)
                and repository['default_branch'], 'The repository could not be read (status %s)' % status)
        live = {'default': repository['default_branch'], 'branches': self.branches(),
                'pulls': [live_pull(row, self.repository) for row in self.pages('pulls?state=open', 'pull requests')], 'compare': {}}
        default = next((branch for branch in live['branches'] if branch['name'] == live['default']), None)
        require(default is not None, 'The default branch %s is not among the branches' % live['default'])
        for branch in live['branches']:
            if branch['name'] == live['default']:
                continue
            status, answer = self.call('GET', 'compare/%s...%s?per_page=1' % (default['sha'], branch['sha']))
            require(status == 200 and isinstance(answer, dict) and whole(answer.get('ahead_by')) and whole(answer.get('behind_by')),
                    '%s could not be compared with %s (status %s)' % (branch['name'], live['default'], status))
            live['compare'][branch['name']] = {'ahead': answer['ahead_by'], 'behind': answer['behind_by'],
                                               'sha': branch['sha'], 'against': default['sha']}
        return checked_live(live)

    def head(self, name):
        """The commit a branch stands on right now, or None when it is gone."""
        status, answer = self.call('GET', 'git/ref/heads/' + urllib.parse.quote(name, safe='/'))
        if status == 404:
            return None
        require(status == 200 and isinstance(answer, dict) and answer.get('ref') == 'refs/heads/' + name
                and isinstance(answer.get('object'), dict) and isinstance(answer['object'].get('sha'), str),
                'The branch %s could not be read (status %s)' % (name, status))
        return answer['object']['sha']

    def delete_branch(self, name):
        """One branch deleted, then a second's rest. True when it was done."""
        for attempt in range(BUSY_TRIES):
            status, answer = self.call('DELETE', ref_path(name))
            self.pause(WRITE_SECONDS)
            if status == 204:
                return True
            wait = busy_seconds(status, answer)
            if wait is None or attempt == BUSY_TRIES - 1:
                return False
            self.pause(wait)
        return False


def carry_out(api, listing, confirm, out=print):
    """Delete what the plan names, then look again. Returns (ok, record)."""
    plan = make_plan(listing, api.survey())
    for line in describe(plan, True):
        out(line)
    if plan['problems']:
        raise CleanupError('Nothing was deleted: %s' % plan['problems'][0])
    require(isinstance(confirm, str) and confirm.strip() == confirmation(plan),
            'Nothing was deleted: the confirmation must be "%s"' % confirmation(plan))
    api.deletable = frozenset(item['entry']['name'] for item in plan['delete'])
    done = {'branches': [], 'moved': [], 'failed': None}
    for item in plan['delete']:
        name, sha = item['entry']['name'], item['entry']['sha']
        if api.head(name) != sha:
            done['moved'].append(name)
            out('left alone, it moved or went while this ran: %s' % name)
            continue
        if not api.delete_branch(name):
            done['failed'] = name
            break
        done['branches'].append(name)
        out('deleted %s (%s)' % (name, sha))
    api.deletable = frozenset()
    # A listing made at once can still show a branch deleted a moment ago; look a few times.
    for attempt in range(LOOKS):
        now = {branch['name']: branch['sha'] for branch in api.branches()}
        still = [name for name in done['branches'] if name in now]
        if not still or attempt == LOOKS - 1:
            break
        api.pause(LOOK_SECONDS)
    after = ['%s was reported deleted and is still listed' % name for name in still]
    after += ['A branch to keep is gone: %s' % item['entry']['name'] for item in plan['keep'] if item['entry']['name'] not in now]
    after += ['A branch that was not to be deleted is gone: %s' % name
              for name in sorted(item['branch']['name'] for item in plan['unlisted'] + plan['changed'] + plan['held']) if name not in now]
    done['left_after'] = len(now)
    done['problems_after'] = after
    ok = done['failed'] is None and not after
    return ok, summary(plan, 'delete', done)


def annotate(record):
    print('::notice title=ArmPort branch cleanup::' + json.dumps(record, sort_keys=True))
    target = os.environ.get('GITHUB_STEP_SUMMARY')
    if target:
        with open(target, 'a', encoding='utf-8') as handle:
            handle.write('### Branch cleanup (%s)\n\n```json\n%s\n```\n' % (record['mode'], json.dumps(record, indent=1, sort_keys=True)))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Old branches removed from a fixed, reviewed list')
    parser.add_argument('command', choices=('plan', 'apply'))
    parser.add_argument('--list', dest='listing')
    parser.add_argument('--repository', default=os.environ.get('GITHUB_REPOSITORY'))
    parser.add_argument('--confirm', default='')
    parser.add_argument('--live', help='plan only: the survey of the branches from a JSON file, not from the API')
    parser.add_argument('--save', help='plan only: write the survey that was used to this file')
    arguments = parser.parse_args(argv)
    try:
        listing = load_listing(arguments.listing)
        require(arguments.repository == listing['repository'], 'The list is for %s' % listing['repository'])
        token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or ''
        if arguments.command == 'plan':
            if arguments.live:
                try:
                    live = checked_live(json.loads(Path(arguments.live).read_text(encoding='utf-8')))
                except (OSError, ValueError) as error:
                    raise CleanupError('The survey cannot be read: %s' % error)
            else:
                live = GitHub(arguments.repository, token).survey()
            if arguments.save:
                Path(arguments.save).write_text(json.dumps(live, indent=1, sort_keys=True) + '\n', encoding='utf-8')
            plan = make_plan(listing, live)
            for line in describe(plan, False):
                print(line)
            annotate(summary(plan, 'dry-run'))
            return 1 if plan['problems'] else 0
        require(not arguments.live and not arguments.save, 'apply reads the branches from the API')
        ok, record = carry_out(GitHub(arguments.repository, token, writes=True), listing, arguments.confirm)
        annotate(record)
        return 0 if ok else 1
    except CleanupError as error:
        print('branch cleanup: %s' % error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
