"""Verify the scenario archive and print its primary and outward-responsibility codes."""

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    with (ROOT / 'scenario_results.csv').open(encoding='utf-8-sig', newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert [row['scenario'] for row in rows] == [f'S{n}' for n in range(5)]
    design = read_json(ROOT / 'design.json')
    for count, row in enumerate(rows):
        folder = ROOT / row['scenario']
        inputs = read_json(folder / 'input.json')
        result = read_json(folder / 'result.json')
        meta = result['_processing']
        removed = {doc['subdoc_id'] for doc in inputs['removed']}
        retained = {doc['subdoc_id'] for doc in inputs['kept']}
        assert removed == set(design['removal_order'][:count])
        assert len(retained) == int(row['retained_documents']) == 9 - count
        assert not removed & retained
        assert meta['body_sha256'] == hashlib.sha256(inputs['text'].encode()).hexdigest()
        assert meta['covered_chars'] == len(inputs['text']) == int(row['covered_chars'])
        assert len(meta['windows']) == int(row['window_count'])
        assert retained == {window['document_id'] for window in meta['windows']}
        for identifier in retained:
            cursor = 0
            for window in meta['windows']:
                if window['document_id'] == identifier:
                    assert window['start'] <= cursor < window['end']
                    cursor = window['end']
        archives = list((folder / 'requests').glob('*/validated.json'))
        assert len(archives) >= len(meta['windows']) + len(meta['synthesis_steps'])
        for archive in archives:
            responses = [read_json(path) for path in archive.parent.glob('*_response.json')]
            assert any(response.get('status') == 'completed' and response.get('model') == design['model']
                       for response in responses)
        for column, dimension in (('T_primary', 'rq5_governance_prototype'),
                                  ('O_primary', 'rq4_outward_responsibility')):
            assert row[column] == result[dimension]['primary'].lower().replace(' ', '_').replace('-', '_')
        print(f"{row['scenario']}: {row['retained_documents']} documents, "
              f"{row['T_primary']}, {row['O_primary']}")


if __name__ == '__main__':
    main()
