#!/usr/bin/env python3
"""Install the ConsolePort controller layer into this checkout (docs/consoleport_controller_handoff.md).

  python3 integrations/consoleport/install.py          install here (idempotent)
  python3 integrations/consoleport/install.py --check  install into a temporary sparse worktree of
                                                       HEAD, run the tests there, change nothing here

Steps (each one is skipped when it is already done, and refused when the target differs):
  1. copy android/java/.../Cp*.java into android/interactive/src/main/java/...
  2. git apply patches/android-wiring.patch   (ClientActivity, ClientCommands, ClientRuntime,
     ControllerManager, InteractiveRfbClient, build_thor_apk.py, test_client_commands_java.py)
  3. git apply patches/guest-armport-interactive.patch   (armport/app/armport_interactive.py)
  4. copy client-patches/0139-*.patch and 0140-*.patch into armport/patches and append them to
     series (refused when another patch already uses 0139 or 0140: renumber first, see the doc)
  5. copy tests/test_consoleport_java.py into tools/android/interactive/

Nothing is built, signed, committed or pushed. upstream/ is never touched.
"""
import filecmp
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
JAVA = Path('android/interactive/src/main/java/io/github/russianranger/cohclientinteractive')
STAGED = HERE / 'android/java/io/github/russianranger/cohclientinteractive'
CLIENT_PATCHES = ('0139-armport-interact-nearest.patch', '0140-armport-controller-hud-state.patch')
REPO_PATCHES = ('patches/android-wiring.patch', 'patches/guest-armport-interactive.patch')
TEST = Path('tools/android/interactive/test_consoleport_java.py')
# Run by --check, from the repository root of the worktree: the layer's own tests and the existing
# ones the wiring touches (test_client_commands_java has one failure before this layer too: its
# version check still names 0.13.95).
KNOWN_FAILURE = 'test_the_new_source_is_part_of_the_apk '
CHECK_TESTS = (('tools/android/interactive', 'test_consoleport_java'),
               ('tools/android/interactive', 'test_client_controller_java'),
               ('tools/android/interactive', 'test_client_sidebar_commands'),
               ('tools/android/interactive', 'test_client_commands_java'),
               ('armport/tests', 'test_client_routing'))


def say(text):
    print('consoleport: ' + text)


def git(root, *args, check=True, input=None):
    result = subprocess.run(['git', *args], cwd=root, capture_output=True, text=True, input=input)
    if check and result.returncode:
        sys.exit('git %s failed:\n%s%s' % (' '.join(args), result.stdout, result.stderr))
    return result


def copy(source, target):
    if target.exists():
        if filecmp.cmp(source, target, shallow=False):
            return False
        sys.exit('%s exists and differs from %s; resolve by hand' % (target, source))
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return True


def apply_patch(root, patch):
    text = patch.read_text()
    if git(root, 'apply', '--reverse', '--check', '-', input=text, check=False).returncode == 0:
        say('already applied: ' + patch.name)
        return
    if git(root, 'apply', '--check', '-', input=text, check=False).returncode == 0:
        git(root, 'apply', '-', input=text)
    else:
        # The files moved on since the patch was made: let git merge it from the recorded blobs.
        result = git(root, 'apply', '--3way', '-', input=text, check=False)
        if result.returncode:
            sys.exit('%s does not apply here; see its hunks in the doc and apply them by hand:\n%s' % (patch.name, result.stderr))
    say('applied ' + patch.name)


def install(root):
    for source in sorted(STAGED.glob('Cp*.java')):
        if copy(source, root / JAVA / source.name):
            say('added ' + str(JAVA / source.name))
    for patch in REPO_PATCHES:
        apply_patch(root, HERE / patch)
    series_path = root / 'armport/patches/series'
    series = [line.strip() for line in series_path.read_text().splitlines() if line.strip()]
    for name in CLIENT_PATCHES:
        number = name[:4]
        clash = [entry for entry in series if entry.startswith(number + '-') and entry != name]
        if clash:
            sys.exit('armport/patches already has %s; renumber %s (file name, series entry and the "patch %s"'
                     ' comments inside it) before installing' % (clash[0], name, number))
        if copy(HERE / 'client-patches' / name, root / 'armport/patches' / name):
            say('added armport/patches/' + name)
        if name not in series:
            series.append(name)
            say('series += ' + name)
    series_path.write_text(''.join(entry + '\n' for entry in series))
    if copy(HERE / 'tests/test_consoleport_java.py', root / TEST):
        say('added ' + str(TEST))
    say('installed. Next: run the tests (see --check), CI for the client patches, then a device test.')


def check():
    work = Path(tempfile.mkdtemp(prefix='consoleport-check-'))
    tree = work / 'tree'
    try:
        git(ROOT, 'worktree', 'add', '--no-checkout', '--detach', str(tree), 'HEAD')
        # Everything but the large data trees (the tests read the game's and the servers' sources).
        git(tree, 'sparse-checkout', 'set', '--no-cone', '/*', '!/upstream/', '/upstream/ouroboros/',
            '!/upstream/ouroboros/data/', '!/upstream/ouroboros/Assets/', '!/native-android/', '!/assets/', '!/database/')
        git(tree, 'checkout', '--detach', 'HEAD')
        # Before the package is committed, check the copy beside this script.
        if not (tree / 'integrations/consoleport/install.py').exists():
            shutil.copytree(HERE, tree / 'integrations/consoleport', ignore=shutil.ignore_patterns('__pycache__'))
        install(tree)
        failed = []
        for folder, module in CHECK_TESTS:
            result = subprocess.run([sys.executable, '-m', 'unittest', module], cwd=tree / folder,
                                    capture_output=True, text=True, timeout=1800)
            summary = (result.stderr.strip().splitlines() or ['?'])[-1]
            problems = [line for line in result.stderr.splitlines() if line.startswith(('FAIL:', 'ERROR:'))]
            known = [line for line in problems if line.startswith('FAIL: ' + KNOWN_FAILURE)]
            say('%-32s %s%s' % (module, summary, ' (the known version check)' if problems and problems == known else ''))
            if result.returncode and problems != known:
                failed.append(module)
                print(result.stderr[-4000:])
        say('check finished; failing: ' + (', '.join(failed) or 'none'))
        return 1 if failed else 0
    finally:
        git(ROOT, 'worktree', 'remove', '--force', str(tree), check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--check']:
        sys.exit(check())
    if sys.argv[1:]:
        sys.exit(__doc__)
    install(ROOT)
