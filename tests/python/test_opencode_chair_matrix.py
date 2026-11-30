"""Comparison failures must remain visible, not become model-task failures."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests/probes'))
SPEC = importlib.util.spec_from_file_location('chair_matrix', ROOT / 'tests/probes/opencode_chair_matrix.py')
matrix = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(matrix)
sys.path.pop(0)


class ChairMatrixTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plan = {'model': 'fixture:12b', 'context': 65536,
                     'profiles': ['full', 'compact'],
                     'schedule': matrix.schedule([211, 212], ['full', 'compact'])}
        for case in self.plan['schedule']:
            directory = self.root / f"{case['profile']}-{case['seed']}"
            (directory / 'wire').mkdir(parents=True)
            (directory / 'runtime').mkdir()
            manifest = {'variant': case['profile'], 'seed': case['seed'], 'requested_model': 'fixture:12b',
                        'source_sha256': {'source.py': 'same-source'}, 'binary_sha256': 'same-binary',
                        'task_sha256': 'same-task', 'limits': {'context': 65536},
                        'profile_sha256': case['profile'], 'profile_bytes': 100}
            result = {**case, 'opencode_version': 'test', 'exit_code': 0, 'seconds': 1,
                      'comparison': {'comparison_valid': True}, 'wire': {'main_requests': [{}]},
                      'score': {'mechanical_pass': True, 'checks': {'published': True, 'report_format': False},
                                'non_gating_checks': ['report_format']}}
            gate = {'connections': '', 'ollama_version': {'version': 'test'},
                    'resident_models': {'models': [{'name': 'fixture:12b', 'digest': 'fixed-model',
                                                   'context_length': 65536}]}}
            for name, value in [('manifest.json', manifest), ('result.json', result),
                                ('wire/preflight-001.json', gate), ('snapshot.json', {})]:
                (directory / name).write_text(json.dumps(value))
            (directory / 'events.jsonl').write_text('')
            (directory / 'runtime/instructions.md').write_text('synthetic')

    def alter(self, file, update):
        path = self.root / 'compact-212' / file
        data = json.loads(path.read_text())
        update(data)
        path.write_text(json.dumps(data))

    def test_rotates_profiles_and_rejects_duplicate_seeds(self):
        cases = matrix.schedule([211, 212, 213, 214], list(matrix.probe.PROFILES))
        self.assertEqual(len(cases), 16)
        self.assertEqual(len({(r['seed'], r['profile']) for r in cases}), 16)
        self.assertEqual({cases[i]['profile'] for i in range(0, 16, 4)}, set(matrix.probe.PROFILES))
        for seeds, profiles in [([1, 1], ['full']), ([1], ['full', 'full']), ([], ['full']), ([1], ['bad'])]:
            with self.assertRaises(ValueError):
                matrix.schedule(seeds, profiles)

    def test_complete_frozen_cohort_is_counted_without_format_gate(self):
        result = matrix.summarize(self.root, self.plan)
        self.assertTrue(result['comparison_valid'])
        self.assertEqual(result['summary']['compact']['mechanical_passes'], 2)
        self.assertEqual(result['summary']['compact']['failed_gates'], {})
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_task_failure_is_valid_evidence_and_retained_in_denominator(self):
        self.alter('result.json', lambda r: r['score'].update(
            mechanical_pass=False, checks={'published': False}))
        result = matrix.summarize(self.root, self.plan)
        self.assertTrue(result['comparison_valid'])
        self.assertEqual(result['summary']['compact']['mechanical_passes'], 1)
        self.assertEqual(result['summary']['compact']['valid_runs'], 2)

    def test_missing_run_is_unknown_not_a_zero_or_a_smaller_denominator(self):
        (self.root / 'compact-212/result.json').unlink()
        result = matrix.summarize(self.root, self.plan)
        self.assertFalse(result['comparison_valid'])
        self.assertIsNone(result['summary']['compact']['mechanical_passes'])
        row = next(r for r in result['runs'] if r['case'] == 'compact-212')
        self.assertIsNone(row['mechanical_pass'])

    def test_changed_sources_invalidate_matched_cohort(self):
        self.alter('manifest.json', lambda r: r['source_sha256'].update({'source.py': 'different'}))
        self.assertFalse(matrix.summarize(self.root, self.plan)['comparison_valid'])

    def test_model_digest_change_invalidates_even_identical_model_names(self):
        self.alter('wire/preflight-001.json', lambda r: r['resident_models']['models'][0].update(digest='changed'))
        result = matrix.summarize(self.root, self.plan)
        self.assertFalse(result['stable_service'])
        self.assertFalse(result['comparison_valid'])

    def test_wrong_backend_context_invalidates_native_config_claim(self):
        self.alter('wire/preflight-001.json', lambda r: r['resident_models']['models'][0].update(context_length=131072))
        self.assertFalse(matrix.summarize(self.root, self.plan)['comparison_valid'])

    def test_nonzero_native_exit_invalidates_a_wire_valid_result(self):
        self.alter('result.json', lambda r: r.update(exit_code=124))
        self.assertFalse(matrix.summarize(self.root, self.plan)['comparison_valid'])

    def test_proxy_error_invalidates_a_wire_valid_result(self):
        self.alter('result.json', lambda r: r.update(proxy_errors=['error-003.txt']))
        self.assertFalse(matrix.summarize(self.root, self.plan)['comparison_valid'])


if __name__ == '__main__':
    unittest.main()
