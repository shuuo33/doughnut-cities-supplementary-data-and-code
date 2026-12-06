from __future__ import annotations

import hashlib
import json
import os

from data_loader import registry_to_markdown, text_windows, document_sections
from prompts import SYSTEM_PROMPT, WINDOW_INSTRUCTION, city_coding_prompt, synthesis_prompt
from schemas import CITY_CODING_SCHEMA, CityBundle

PIPELINE_VERSION = 'document-windows-v2'


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


class LLMAgentRunner:
    def __init__(self, model: str = 'gpt-6.1-sol', temperature: float = 0,
                 max_output_tokens: int = 2500, dry_run: bool = False,
                 window_chars: int = 45000, overlap_chars: int = 1000,
                 synthesis_chars: int = 45000) -> None:
        if window_chars <= 0 or not 0 <= overlap_chars < window_chars:
            raise ValueError('Invalid window size or overlap')
        if synthesis_chars <= 0:
            raise ValueError('synthesis_chars must be positive')
        self.model = os.getenv('OPENAI_MODEL', model)
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.dry_run = dry_run
        self.window_chars = window_chars
        self.overlap_chars = overlap_chars
        self.synthesis_chars = synthesis_chars
        self.client = None
        if not dry_run:
            from openai import OpenAI
            self.client = OpenAI()

    def fingerprint(self, bundle: CityBundle) -> str:
        return digest({
            'version': PIPELINE_VERSION, 'city': bundle.city,
            'documents': bundle.documents, 'text': bundle.text,
            'model': self.model, 'temperature': self.temperature,
            'max_output_tokens': self.max_output_tokens,
            'window_chars': self.window_chars, 'overlap_chars': self.overlap_chars,
            'synthesis_chars': self.synthesis_chars, 'schema': CITY_CODING_SCHEMA,
            'system_prompt': SYSTEM_PROMPT, 'window_instruction': WINDOW_INSTRUCTION,
            'coding_template': city_coding_prompt('', '', ''),
            'synthesis_template': synthesis_prompt('', '', []),
        })

    @staticmethod
    def validate_result(result: dict, city: str) -> None:
        if not isinstance(result, dict) or result.get('city') != city:
            raise ValueError(f'Unexpected city in result for {city}')
        for key in CITY_CODING_SCHEMA['required']:
            if key not in result:
                raise ValueError(f'Missing result field: {key}')
        for key in ('rq1_framework_use', 'rq2_governance_entry',
                    'rq3_normative_orientation', 'rq4_outward_responsibility',
                    'institutional_depth', 'rq5_governance_prototype'):
            if not isinstance(result[key], dict) or not result[key].get('primary'):
                raise ValueError(f'Missing primary code: {key}')

    def can_resume(self, result: dict, bundle: CityBundle) -> bool:
        try:
            self.validate_result(result, bundle.city)
            info = result['_processing']
            return (info['mode'] == 'api' and
                    info['fingerprint'] == self.fingerprint(bundle) and
                    info['covered_chars'] == len(bundle.text))
        except (KeyError, ValueError, TypeError):
            return False

    def _request(self, prompt: str, city: str) -> dict:
        response = self.client.responses.create(
            model=self.model,
            input=[{'role': 'system', 'content': SYSTEM_PROMPT},
                   {'role': 'user', 'content': prompt}],
            text={'format': {'type': 'json_schema', 'name': 'city_doughnut_coding',
                             'strict': True, 'schema': CITY_CODING_SCHEMA}},
            temperature=self.temperature, max_output_tokens=self.max_output_tokens,
        )
        if getattr(response, 'status', None) != 'completed':
            raise RuntimeError(f'Incomplete API response for {city}: '
                               f'{getattr(response, "incomplete_details", None)}')
        result = json.loads(response.output_text)
        self.validate_result(result, city)
        return result

    def _groups(self, reports: list[dict], city: str, registry: str) -> list[list[dict]]:
        """Pack complete reports; never slice reports or silently discard them."""
        groups = []
        current = []
        for report in reports:
            if len(synthesis_prompt(city, registry, [report])) > self.synthesis_chars:
                raise ValueError('One synthesis report exceeds synthesis_chars; '
                                 'increase synthesis_chars. No text was truncated.')
            if current and len(synthesis_prompt(city, registry, current + [report])) > self.synthesis_chars:
                groups.append(current)
                current = []
            current.append(report)
        if current:
            groups.append(current)
        return groups

    def code_city(self, bundle: CityBundle) -> dict:
        if not bundle.text.strip():
            raise ValueError(f'Empty city body text: {bundle.city}')
        registry = registry_to_markdown(bundle.documents)
        sections = document_sections(bundle)
        windows = [(doc_id, start, end, text) for doc_id, body in sections
                   for start, end, text in text_windows(body, self.window_chars, self.overlap_chars)]
        for doc_id, body in sections:
            cursor = 0
            for current_id, start, end, text in windows:
                if current_id != doc_id:
                    continue
                if start > cursor or text != body[start:end]:
                    raise ValueError(f'Window coverage gap: {doc_id}')
                cursor = max(cursor, end)
            if cursor != len(body):
                raise ValueError(f'Incomplete document coverage: {doc_id}')
        info = {
            'version': PIPELINE_VERSION, 'mode': 'dry_run' if self.dry_run else 'api',
            'model': self.model, 'fingerprint': self.fingerprint(bundle),
            'body_sha256': hashlib.sha256(bundle.text.encode('utf-8')).hexdigest(),
            'body_chars': len(bundle.text), 'covered_chars': len(bundle.text),
            'window_chars': self.window_chars, 'overlap_chars': self.overlap_chars,
            'document_count': len(sections), 'window_count': len(windows), 'windows': [], 'synthesis_steps': [],
        }
        reports = []
        for index, (doc_id, start, end, text) in enumerate(windows, 1):
            prompt = (f'Document ID: {doc_id}. Evidence must be verbatim excerpts from this window; use an empty evidence list when absent.\n' + city_coding_prompt(bundle.city, registry, text))
            # A single-window case sees the complete body and needs no synthesis.
            if len(windows) > 1:
                prompt = (WINDOW_INSTRUCTION + f'\nWindow {index}/{len(windows)}; '
                          f'document character range [{start}, {end}).\n' + prompt)
            record = {'document_id': doc_id, 'window': index, 'start': start, 'end': end,
                      'chars': end - start,
                      'text_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
                      'prompt_sha256': hashlib.sha256(prompt.encode('utf-8')).hexdigest()}
            if self.dry_run:
                # Full prompt retained so a dry run can verify actual input coverage.
                record['prompt'] = prompt
            else:
                record['result'] = self._request(prompt, bundle.city)
                # Reject unsupported quotations before any aggregation.
                for value in record['result'].values():
                    if isinstance(value, dict) and 'evidence' in value:
                        for evidence in value['evidence']:
                            quote = evidence['quote_or_paraphrase']
                            if not quote.strip() or ' '.join(quote.split()) not in ' '.join(text.split()):
                                raise ValueError(f'Unlocatable evidence: {bundle.city}/{doc_id}/{index}')
                            evidence['document_title'] = f"[{doc_id}] " + evidence['document_title']
                reports.append(record['result'])
            info['windows'].append(record)

        if self.dry_run:
            return {'city': bundle.city, 'model': self.model, '_processing': info}

        level = 0
        while len(reports) > 1:
            groups = self._groups(reports, bundle.city, registry)
            if len(groups) >= len(reports):
                raise ValueError('Synthesis cannot reduce reports at this budget; '
                                 'increase synthesis_chars. No report was discarded.')
            level += 1
            merged = []
            for group_index, group in enumerate(groups, 1):
                if len(group) == 1:
                    merged.append(group[0])
                    continue
                prompt = synthesis_prompt(bundle.city, registry, group)
                result = self._request(prompt, bundle.city)
                info['synthesis_steps'].append({
                    'level': level, 'group': group_index, 'input_reports': group,
                    'prompt_sha256': hashlib.sha256(prompt.encode('utf-8')).hexdigest(),
                    'result': result,
                })
                merged.append(result)
            reports = merged
        result = dict(reports[0])
        sources = {' '.join(body.split()) for _, body in sections}
        for value in result.values():
            if isinstance(value, dict) and 'evidence' in value:
                for evidence in value['evidence']:
                    quote = ' '.join(evidence['quote_or_paraphrase'].split())
                    if not quote or not any(quote in source for source in sources):
                        raise ValueError(f'Unlocatable synthesis evidence: {bundle.city}')
        result['_processing'] = info
        return result
