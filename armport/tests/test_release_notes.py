#!/usr/bin/env python3
"""The APK release's notes (owner, 2026-12-23: "Many of the release notes on the APKs are very
verbose. Going forward I would only like the changes documented in 50 lines or less. There is no
need to have an essay every single time.")."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'armport/app'))
import build_thor_apk  # noqa: E402

WORKFLOW = ROOT / '.github/workflows/armport-thor-apk.yml'
LIMIT = 50


class ReleaseNotes(unittest.TestCase):
    def notes(self):
        text = WORKFLOW.read_text()
        body = text[text.index('          cat > notes.md <<EOF\n') + len('          cat > notes.md <<EOF\n'):]
        body = body[:body.index('          EOF\n')]
        return [line[10:] if line.startswith('          ') else line for line in body.split('\n')[:-1]], text

    def test_the_notes_are_this_releases_changes_in_fifty_lines_or_fewer(self):
        lines, text = self.notes()
        # One more line is added below the block (which MapServer the APK carries).
        appended = len(re.findall(r'echo "Servers: [^\n]*" >> notes\.md', text))
        self.assertEqual(appended, 3)                              # three branches, one of them runs
        self.assertLessEqual(len(lines) + 1, LIMIT)
        self.assertTrue(all(len(line) <= 120 for line in lines))
        version = build_thor_apk.VERSION_NAME
        self.assertTrue(lines[0].startswith('COH Atlas Gameplay %s for the AYN Thor' % version))
        self.assertIn('Changes in ' + version, lines)
        self.assertIn('Test sheet: docs/thor-tests/THOR-TEST-%s.md.' % version, lines[-1])
        # Only this release: no block carried over from an earlier one.
        self.assertEqual([line for line in lines if re.match(r'(From|New in) \d+\.\d+', line)], [])
        earlier = {match for line in lines for match in re.findall(r'\b\d+\.\d+\.\d+\b', line)} - {version}
        self.assertLessEqual(len(earlier), 1, earlier)             # at most the version it updates
        self.assertGreaterEqual(sum(line.startswith('- ') for line in lines), 3)

    def test_the_release_is_made_from_those_notes(self):
        _, text = self.notes()
        version = build_thor_apk.VERSION_NAME
        self.assertIn('gh release create "coh-atlas-gameplay-v%s" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" \\\n'
                      '            --latest --title "COH Atlas Gameplay %s" --notes-file notes.md \\\n' % (version, version), text)
        self.assertEqual(text.count('notes.md <<EOF'), 1)


if __name__ == '__main__':
    unittest.main()
