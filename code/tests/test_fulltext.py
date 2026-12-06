import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_loader import text_windows, build_city_bundles, split_city_sections, document_sections
from openai_agents import LLMAgentRunner
from schemas import CITY_CODING_SCHEMA, CityBundle


def coding(city='Test'):
    result = {'city': city, 'audit_flag': 'needs researcher review',
              'researcher_review_reason': 'Test response', 'boundary_case': False,
              'boundary_case_note': None}
    for key in ('rq1_framework_use', 'rq2_governance_entry', 'rq3_normative_orientation',
                'rq4_outward_responsibility', 'institutional_depth', 'rq5_governance_prototype'):
        result[key] = {'primary': 'Test', 'secondary': None, 'rationale': 'test',
                       'confidence': 0.5, 'evidence': []}
    return result


class FullTextTests(unittest.TestCase):
    def test_window_reconstruction(self):
        for n in (1, 44999, 45000, 45001, 90000, 761160):
            text = ('前文\r\n中间🙂后文\n' * (n // 10 + 1))[:n]
            windows = list(text_windows(text))
            rebuilt = ''
            previous_end = 0
            for start, end, body in windows:
                self.assertEqual(body, text[start:end])
                self.assertLessEqual(start, previous_end)
                rebuilt += body[max(0, previous_end - start):]
                previous_end = end
            self.assertEqual(rebuilt, text)

    def test_document_boundaries_and_repeated_titles(self):
        body = 'City\nTitle\nfirst body\nTitle\nsecond body'
        bundle = CityBundle('City', [
            {'subdoc_id': '1.1', 'document_title': 'Title'},
            {'subdoc_id': '1.2', 'document_title': 'Title'}], body)
        sections = document_sections(bundle)
        self.assertEqual(''.join(text for _, text in sections), body)
        self.assertNotIn('second body', sections[0][1])
        self.assertIn('second body', sections[1][1])

    def test_missing_document_heading_fails(self):
        with self.assertRaises(ValueError):
            document_sections(CityBundle('City', [
                {'subdoc_id': '1.1', 'document_title': 'Missing'}], 'body'))

    def test_unlocatable_window_quote_fails(self):
        runner = LLMAgentRunner(dry_run=True)
        runner.dry_run = False
        result = coding()
        result['rq1_framework_use']['evidence'] = [{
            'document_title': 'title', 'quote_or_paraphrase': 'invented quote',
            'evidentiary_weight': 'A'}]
        runner._request = lambda *args: copy.deepcopy(result)
        with self.assertRaisesRegex(ValueError, 'Unlocatable evidence'):
            runner.code_city(CityBundle('Test', [], 'actual source text'))

    def test_invalid_window_settings(self):
        for size, overlap in ((0, 0), (2, 2), (10, -1)):
            with self.assertRaises(ValueError):
                list(text_windows('body', size, overlap))

    def test_split_preserves_line_endings(self):
        text = 'Contents\r\nA\r\nbody \r\n\r\nB\r\ntail\n'
        self.assertEqual(split_city_sections(text, ['A', 'B']),
                         {'A': 'A\r\nbody \r\n\r\n', 'B': 'B\r\ntail\n'})

    def test_real_corpus_full_coverage(self):
        root = Path(__file__).resolve().parents[2]
        bundles = build_city_bundles(root/'inputs/document_registry.csv',
                                     city_text_dir=root/'inputs/cities')
        self.assertEqual(len(bundles), 44)
        for bundle in bundles:
            cursor = 0
            for start, end, body in text_windows(bundle.text):
                self.assertLessEqual(start, cursor)
                self.assertEqual(body, bundle.text[start:end])
                cursor = end
            self.assertEqual(cursor, len(bundle.text))
        self.assertGreater(len(bundles[0].text), 500000)

    def test_all_window_requests_and_synthesis(self):
        bundle = CityBundle('Test', [], 'HEAD' + 'MIDDLE'*100 + 'TAIL')
        runner = LLMAgentRunner(dry_run=True, window_chars=100, overlap_chars=10,
                               synthesis_chars=10000)
        runner.dry_run = False
        calls = []
        def create(**kwargs):
            calls.append(kwargs['input'][1]['content'])
            return SimpleNamespace(status='completed', output_text=json.dumps(coding()))
        runner.client = SimpleNamespace(responses=SimpleNamespace(create=create))
        result = runner.code_city(bundle)
        windows = list(text_windows(bundle.text, 100, 10))
        self.assertGreater(len(calls), len(windows))
        for prompt, (_, _, text) in zip(calls, windows):
            self.assertIn(text, prompt)
        self.assertEqual(len(result['_processing']['windows']), len(windows))
        self.assertTrue(runner.can_resume(result, bundle))
        result['_processing']['mode'] = 'dry_run'
        self.assertFalse(runner.can_resume(result, bundle))
        self.assertFalse(runner.can_resume({'city': 'Test'}, bundle))

    def test_resume_rejects_changed_body(self):
        runner = LLMAgentRunner(dry_run=True)
        bundle = CityBundle('Test', [], 'original')
        result = coding()
        result['_processing'] = {'mode': 'api', 'fingerprint': runner.fingerprint(bundle),
                                 'covered_chars': len(bundle.text)}
        self.assertTrue(runner.can_resume(result, bundle))
        self.assertFalse(runner.can_resume(result, CityBundle('Test', [], 'changed!')))

    def test_no_synthesis_report_is_cut(self):
        runner = LLMAgentRunner(dry_run=True, synthesis_chars=500)
        with self.assertRaises(ValueError):
            runner._groups([coding()], 'Test', '')

    def test_incomplete_response_fails(self):
        runner = LLMAgentRunner(dry_run=True)
        runner.client = SimpleNamespace(responses=SimpleNamespace(
            create=lambda **kwargs: SimpleNamespace(status='incomplete', output_text='{}')))
        with self.assertRaises(RuntimeError):
            runner._request('test', 'Test')

    def test_empty_body_fails(self):
        with self.assertRaises(ValueError):
            LLMAgentRunner(dry_run=True).code_city(CityBundle('Test', [], ' '))


if __name__ == '__main__':
    unittest.main()
