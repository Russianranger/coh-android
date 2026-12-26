"""A workflow of the earlier tracks is read where it is kept now (archived.py)."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import archived

ROOT = Path(__file__).resolve().parents[3]


class LocatedTests(unittest.TestCase):
    def test_a_file_that_is_there_is_itself(self):
        for path in (ROOT/'.github/workflows/armport-build.yml', Path(__file__), ROOT/'README.md'):
            self.assertEqual(archived.located(path), path)

    def test_a_moved_workflow_is_its_archived_copy_with_the_same_name(self):
        old = ROOT/'.github/workflows/android-client-loading.yml'
        self.assertFalse(old.exists())
        found = archived.located(old)
        self.assertEqual(found, ROOT/'archive/workflows/android-client-loading.yml')
        self.assertTrue(found.is_file() and not found.is_symlink())
        self.assertEqual(found.name, old.name)
        self.assertEqual(archived.located(str(old)), found)

    def test_only_a_workflow_path_is_looked_up_in_the_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'archive/workflows').mkdir(parents=True)
            (root/'archive/workflows/one.yml').write_text('kept')
            (root/'archive/workflows/notes.txt').write_text('kept')
            self.assertEqual(archived.located(root/'.github/workflows/one.yml').read_text(), 'kept')
            for path in (root/'.github/workflows/two.yml', root/'.github/one.yml', root/'workflows/one.yml',
                         root/'docs/workflows/one.yml', root/'.github/workflows/sub/one.yml', root/'one.yml'):
                self.assertEqual(archived.located(path), path)
                self.assertFalse(archived.located(path).exists())
            (root/'.github/workflows').mkdir(parents=True)
            (root/'.github/workflows/one.yml').write_text('live')
            self.assertEqual(archived.located(root/'.github/workflows/one.yml').read_text(), 'live')


LOAD_BY_PATH = """
import importlib.util, sys
from pathlib import Path
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module
there = Path(sys.argv[1])
alone = load('builder_alone', sys.argv[3])    # a copy with no other file beside it
assert alone.located(there) == there and alone.file_pin(there) == alone.checked_file(there), 'a path that exists needs nothing else'
module = load('builder_by_path', there)
assert module.located(there) == there and module.file_pin(there) == alone.file_pin(there)
assert module.file_pin(there)['bytes'] == there.stat().st_size
old = Path(sys.argv[2])/'.github/workflows/android-client-loading.yml'
kept = Path(sys.argv[2])/'archive/workflows/android-client-loading.yml'
assert not old.exists() and module.located(old) == kept
assert module.file_pin(old) == module.file_pin(kept) == module.checked_file(old) == module.checked_file(kept)
for missing in (Path(sys.argv[2])/'.github/workflows/never-there.yml', Path(sys.argv[2])/'never-there.txt'):
    assert module.located(missing) == missing
    try: module.checked_file(missing)
    except ValueError as error: assert str(error) == 'Missing or linked APK payload: ' + missing.name, error
    else: raise AssertionError('a missing file was accepted')
    try: module.file_pin(missing)
    except FileNotFoundError: pass
    else: raise AssertionError('a missing file was pinned')
print('loaded by path')
"""


class BuilderLoadedByPathTests(unittest.TestCase):
    """armport/app/interactive_host.py reaches build_apk.py through loaders that give its path only."""

    def test_the_builder_loads_and_reads_without_its_folder_on_the_module_path(self):
        builder = Path(__file__).with_name('build_apk.py')
        with tempfile.TemporaryDirectory() as elsewhere:
            alone = Path(elsewhere)/'copy'/'build_apk.py'
            alone.parent.mkdir()
            alone.write_bytes(builder.read_bytes())
            result = subprocess.run([sys.executable, '-I', '-c', LOAD_BY_PATH, str(builder), str(ROOT), str(alone)],
                                    cwd=elsewhere, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, 'loaded by path'), result.stdout)

    def test_the_builder_has_no_module_level_import_of_a_file_beside_it(self):
        import ast
        folder = Path(__file__).parent
        tree = ast.parse(folder.joinpath('build_apk.py').read_text())
        named = {alias.name.split('.')[0] for node in tree.body if isinstance(node, ast.Import) for alias in node.names}
        named |= {node.module.split('.')[0] for node in tree.body if isinstance(node, ast.ImportFrom) and node.module}
        self.assertEqual(sorted(name for name in named if folder.joinpath(name + '.py').exists()), [])


if __name__ == '__main__':
    unittest.main()
