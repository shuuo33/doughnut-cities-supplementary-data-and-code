"""Run the previously specified nested omissions on the revised Nanaimo corpus."""
import csv
import hashlib
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import openai_agents
from data_loader import load_registry
from openai_agents import LLMAgentRunner
from pipeline import flatten_result
from run_logged import LoggedRunner, dump
from schemas import CityBundle

OUT = Path(__file__).resolve().parents[1]
SOURCE = OUT / 'source'
MODEL = 'gpt-6.1-sol'
REMOVAL_ORDER = ['C27D02', 'C27D01', 'C27_CITYPLAN', 'C27D07']


def prepare():
    text = (SOURCE / 'cities/Nanaimo.txt').read_text(encoding='utf-8')
    registry = [r for r in load_registry(SOURCE / 'document_registry.csv') if r['city'] == 'Nanaimo']
    prior = next(r for r in load_registry(SOURCE / 'previous_document_registry.csv')
                 if r['subdoc_id'] == '24.3' and r['city'] == 'Nanaimo')
    registry.insert(2, dict(prior, city_id='27', subdoc_id='C27_CITYPLAN'))
    starts = []
    cursor = 0
    for row in registry:
        pattern = '^' + re.escape(row['document_title']) + r'[ \t]*\n[ \t]*Time:'
        match = re.compile(pattern, re.M).search(text, cursor)
        if not match:
            raise ValueError(f"No metadata boundary for {row['subdoc_id']}")
        starts.append(match.start())
        cursor = match.end()
    ends = starts[1:] + [len(text)]
    documents = [(row, text[start:end]) for row, start, end in zip(registry, starts, ends, strict=True)]
    prefix = text[:starts[0]]
    assert prefix.strip() == 'Nanaimo'
    assert prefix + ''.join(body for _, body in documents) == text
    assert 'integratedactionplan.pdf' in documents[-2][1][:700]
    assert 'city-plan---low-resolution-2022-jul-04.pdf' in documents[2][1][:700]
    dump(OUT / 'document_boundaries.json', [
        dict(row, start=start, end=end, sha256=hashlib.sha256(body.encode()).hexdigest())
        for (row, body), start, end in zip(documents, starts, ends, strict=True)
    ])
    scenarios = {}
    for n in range(5):
        removed = REMOVAL_ORDER[:n]
        kept = [(row, body) for row, body in documents if row['subdoc_id'] not in removed]
        sections = [(row['subdoc_id'], (prefix if i == 0 else '') + body)
                    for i, (row, body) in enumerate(kept)]
        bundle = CityBundle('Nanaimo', [r for r, _ in kept], ''.join(t for _, t in sections))
        bundle.explicit_sections = sections
        assert len(sections) == 9 - n and not set(removed).intersection(d for d, _ in sections)
        folder = OUT / f'S{n}'
        dump(folder / 'input.json', {'removed': [r for r, _ in documents if r['subdoc_id'] in removed],
                                     'kept': bundle.documents, 'text': bundle.text})
        scenarios[n] = bundle
    return scenarios


def sections_for_scenario(bundle):
    return bundle.explicit_sections


def make_runner(n):
    return LoggedRunner(OUT / f'S{n}' / 'requests', model=MODEL, max_output_tokens=6000)


def parse_row(n, bundle, result):
    row = flatten_result(result, bundle, 27)
    meta = result['_processing']
    assert meta['covered_chars'] == len(bundle.text)
    return {'scenario': f'S{n}', 'removed_ids': ','.join(REMOVAL_ORDER[:n]),
            'retained_documents': len(bundle.documents), 'covered_chars': meta['covered_chars'],
            'window_count': meta['window_count'],
            **{k: v for k, v in row.items() if k.endswith('_primary') or k in
               {'T_status', 'coding_confidence', 'audit_reasons'}}}


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s',
                        handlers=[logging.FileHandler(OUT / 'run.log'), logging.StreamHandler()])
    logging.getLogger('httpx').setLevel(logging.WARNING)
    scenarios = prepare()
    openai_agents.document_sections = sections_for_scenario
    dry = LLMAgentRunner(model=MODEL, dry_run=True, max_output_tokens=6000)
    tasks = []
    for n, bundle in scenarios.items():
        result = dry.code_city(bundle)
        tasks.extend((n, bundle, record['prompt']) for record in result['_processing']['windows'])
    dump(OUT / 'design.json', {'model': MODEL, 'removal_order': REMOVAL_ORDER,
                              'total_planned_window_calls': len(tasks), 'baseline_documents': 9})
    if not os.environ.get('OPENAI_API_KEY'):
        raise SystemExit('Set OPENAI_API_KEY for the real API run')
    if not os.environ.get('OPENAI_BASE_URL'):
        raise SystemExit('Set OPENAI_BASE_URL to your Responses API endpoint.')
    runners = {n: make_runner(n) for n in scenarios}
    for n, runner in runners.items():
        runner._source_text = scenarios[n].text

    def window(task):
        n, _, prompt = task
        runners[n]._request(prompt, 'Nanaimo')

    # The exact window prompts produced by the normal pipeline are submitted in parallel.
    # City synthesis then reads those validated request artifacts in original order.
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(window, task) for task in tasks]
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                logging.warning('Window prefetch failed (%s); will retry during scenario run', type(exc).__name__)

    def finish(n, bundle):
        folder = OUT / f'S{n}'
        path = folder / 'result.json'
        runner = runners[n]
        result = json.loads(path.read_text()) if path.exists() else None
        if result is None or not runner.can_resume(result, bundle):
            result = runner.code_city(bundle)
            dump(path, result)
        row = parse_row(n, bundle, result)
        logging.info('S%s complete with %s', n, row['T_primary'])
        return row

    rows = {}
    failures = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        pending = {pool.submit(finish, n, bundle): n for n, bundle in scenarios.items()}
        for future in as_completed(pending):
            n = pending[future]
            try:
                rows[n] = future.result()
            except Exception as exc:
                failures[n] = str(exc)
            dump(OUT / 'status.json', {'completed': rows, 'failures': failures})
    if rows:
        with (OUT / 'scenario_results.csv').open('w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(next(iter(rows.values()))))
            writer.writeheader()
            writer.writerows(rows[n] for n in sorted(rows))
    return 0 if len(rows) == 5 else 1


if __name__ == '__main__':
    raise SystemExit(main())
