"""14.0.16: the guest report always fits the app's bound, and every writer uses the one bounded writer.

Thor 14.0.15: a 52-minute session produced a report over 2 MiB; the normal writer refused it, the
exception handler wrote all of it anyway, and the app refused that file at every later Play.
"""
import importlib.util
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('coh_android_diagnostic_bound', ROOT / 'android/guest/diagnostic.py')
diagnostic = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = diagnostic
SPEC.loader.exec_module(diagnostic)

LIMIT = 2 * 1024 * 1024


def child(label, output, exit_code=0):
    return {'label': label, 'elapsed_seconds': 0.1, 'exit_code': exit_code, 'forced_stop': False,
            'output_capture_closed': True, 'input_closed': True, 'output': output}


def report(children, **extra):
    value = {'format': 1, 'session_id': 'a' * 32, 'status': 'failed', 'passed': False,
             'failures': ['Saved character differs from the observed graphical connection'],
             'cleanup_complete': True, 'cleanup': {'postgres_graceful': True, 'owned_processes_reaped': True},
             'cleanup_execution': {'diagnostic_initialized': True, 'wine_started': True, 'owned_child_count': len(children)},
             'processes': children}
    value.update(extra)
    return value


def cleanup_rows_intact(test, before, after):
    """What ClientAcceptance.cleanupSafe reads: one entry per child with its exit and closure."""
    test.assertEqual(len(after['processes']), len(before['processes']))
    test.assertEqual(after['cleanup_execution']['owned_child_count'], len(after['processes']))
    for old, new in zip(before['processes'], after['processes']):
        for key in ('label', 'exit_code', 'input_closed', 'output_capture_closed'):
            test.assertEqual(new[key], old[key])
    test.assertEqual(after['cleanup'], before['cleanup'])
    test.assertEqual(after['failures'], before['failures'])
    test.assertEqual((after['status'], after['passed'], after['session_id']), (before['status'], before['passed'], before['session_id']))


class ReportBound(unittest.TestCase):
    def document(self, value, secrets=()):
        text = diagnostic.report_document(value, set(secrets))
        self.assertLessEqual(len(text.encode()), LIMIT)
        self.assertTrue(text.endswith('\n'))
        return json.loads(text)

    def test_an_ordinary_report_is_whole_and_only_successful_sql_reads_are_summarized(self):
        rows = '[{"containerid":1,"mapid":71}]\n' * 200
        value = report([child('sql-fixture', rows), child('sql-fixture', 'ERROR: relation missing\n' * 100, exit_code=1),
                        child('local-dbserver', 'x' * 16000)], character_zoning={'memory_trace': {'samples': list(range(100))}})
        result = self.document(value)
        self.assertNotIn('report_bound', result)
        ok, failed, server = result['processes']
        self.assertEqual(ok['output'], rows[-256:])
        self.assertEqual(ok['output_chars'], len(rows))
        self.assertRegex(ok['output_sha256'], '^[0-9a-f]{64}$')
        self.assertEqual(failed['output'], 'ERROR: relation missing\n' * 100)       # a failure keeps its text
        self.assertEqual(server['output'], 'x' * 16000)
        self.assertEqual(result['character_zoning'], value['character_zoning'])
        cleanup_rows_intact(self, value, result)
        self.assertEqual(value['processes'][0]['output'], rows)                     # the live report is not edited

    def test_the_thor_shape_fits_without_losing_a_child(self):
        # 172 SQL reads and many zone servers and spares, each at the recorder's 16,384 characters.
        children = [child('sql-fixture', 'r' * 6000) for _ in range(172)]
        children += [child('local-character-zoning-spare-%d' % n, 's' * 16384) for n in range(150)]
        value = report(children, character_zoning={'memory_trace': {'samples': ['m' * 200] * 2000},
                                                   'thread_waits': {'rows': ['t' * 100] * 2000}, 'stock_travel': {'atlas_tree': {'route': 'zones'}}})
        self.assertGreater(len(json.dumps(value, indent=2).encode()), LIMIT)
        result = self.document(value)
        self.assertEqual(result['report_bound']['steps'], ['process_output_tails'])
        self.assertGreater(result['report_bound']['original_bytes'], LIMIT - 64 * 1024)
        self.assertEqual(len(result['processes'][-1]['output']), 2048)
        self.assertEqual(result['processes'][-1]['output_chars'], 16384)
        self.assertEqual(result['character_zoning'], value['character_zoning'])     # sampling kept: the tails were enough
        cleanup_rows_intact(self, value, result)

    def test_optional_sections_go_next_in_order_and_say_how_large_they_were(self):
        value = report([child('local-dbserver', 'x' * 100)],
                       character_zoning={'thread_waits': {'rows': ['t' * 1000] * 1500}, 'memory_trace': {'samples': ['m' * 1000] * 1500},
                                         'stock_travel': {'arrivals': 6}})
        result = self.document(value)
        self.assertEqual(result['report_bound']['steps'], ['process_output_tails', 'omitted:character_zoning.thread_waits'])
        self.assertEqual(result['character_zoning']['thread_waits']['omitted_for_report_bound'], True)
        self.assertGreater(result['character_zoning']['thread_waits']['bytes'], 1500000)
        self.assertEqual(result['character_zoning']['memory_trace'], value['character_zoning']['memory_trace'])
        self.assertEqual(result['character_zoning']['stock_travel'], {'arrivals': 6})
        cleanup_rows_intact(self, value, result)

    def test_a_report_nothing_ordinary_can_reduce_becomes_a_minimal_valid_record(self):
        value = report([child('local-dbserver', 'x' * 100), child('sql-fixture', 'y' * 100)], unknown_section={'rows': ['z' * 1000] * 3000},
                       client_quit_save={'rows_verified': True})
        result = self.document(value)
        self.assertEqual(result['report_bound']['steps'][-1], 'minimal_record')
        self.assertIn('unknown_section', result['report_bound']['dropped_keys'])
        self.assertNotIn('unknown_section', result)
        self.assertEqual(result['client_quit_save'], {'rows_verified': True})
        self.assertNotIn('output', result['processes'][0])
        cleanup_rows_intact(self, value, result)

    def test_exactly_at_the_target_is_untouched_and_one_byte_over_is_reduced(self):
        def sized(extra):
            return report([child('local-dbserver', 'x' * 3000)], pad='p' * extra)
        base = len((json.dumps(sized(0), indent=2) + '\n').encode())
        at = sized(diagnostic.REPORT_TARGET_BYTES - base)
        self.assertEqual(len((json.dumps(at, indent=2) + '\n').encode()), diagnostic.REPORT_TARGET_BYTES)
        self.assertNotIn('report_bound', self.document(at))
        over = self.document(sized(diagnostic.REPORT_TARGET_BYTES - base + 1))
        self.assertEqual(over['report_bound']['steps'][0], 'process_output_tails')

    def test_secrets_are_redacted_before_anything_is_measured_or_cut(self):
        value = report([child('local-dbserver', 'password=hunter2secret ' * 2000)], note='hunter2secret')
        text = diagnostic.report_document(value, {'hunter2secret'})
        self.assertNotIn('hunter2secret', text)

    def test_every_writer_of_the_report_takes_its_text_from_the_bounded_writer(self):
        guest = ROOT / 'android/guest'
        for name in ('client_startup_diagnostic.py', 'client_interactive_diagnostic.py', 'client_login_diagnostic.py',
                     'character_creation_diagnostic.py', 'local_character_server.py'):
            source = (guest / name).read_text()
            writes = re.findall(r"private_write\([^\n]*'latest-report\.json'[^\n]*", source)
            self.assertTrue(writes, name)
            for line in writes:
                self.assertTrue('report_document(' in line or re.search(r"'latest-report\.json', document\)", line), (name, line))
                self.assertNotIn('json.dumps', line, name)
        startup = (guest / 'client_startup_diagnostic.py').read_text()
        self.assertIn("document = base.report_document(context.report, context.secrets)\n    base.private_write(args.state / 'latest-report.json', document)", startup)
        self.assertEqual(diagnostic.REPORT_LIMIT_BYTES, LIMIT)
        java = (ROOT / 'android/recovery/src/main/java/io/github/russianranger/cohclientinteractive/ClientReports.java').read_text()
        self.assertIn('MAX_JSON_BYTES = 2L * 1024 * 1024', java)


if __name__ == '__main__':
    unittest.main()
