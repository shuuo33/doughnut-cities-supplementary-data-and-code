"""Verify the archived data and reconcile case-level decisions without API calls."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from pipeline import flatten_result
from schemas import CityBundle

ROOT = Path(__file__).resolve().parents[1]


def rows(path):
    with (ROOT / path).open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def main():
    for line in (ROOT / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        checksum, path = line.split('  ', 1)
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == checksum, path

    predicted = rows('outputs/AI_Predicted_Results.csv')
    reviewed = rows('data/Final_Results_After_Human_Review.csv')
    model = {(r['city_no'], r['city']): r['T_primary'] for r in predicted}
    assert len(model) == len(reviewed) == 44
    assert set(model) == {(r['city_no'], r['city']) for r in reviewed}
    archived = {}
    for path in (ROOT / 'outputs/cities').glob('*/result.json'):
        result = json.loads(path.read_text(encoding='utf-8'))
        source = json.loads(path.with_name('input.json').read_text(encoding='utf-8'))
        bundle = CityBundle(source['city'], source['documents'], source['text'])
        assert result['_processing']['body_sha256'] == hashlib.sha256(bundle.text.encode()).hexdigest()
        assert result['_processing']['covered_chars'] == len(bundle.text)
        case_number = source['documents'][0]['city_id']
        archived[(str(case_number), bundle.city)] = {
            key: str(value) for key, value in flatten_result(result, bundle, case_number).items()
        }
    assert archived == {(r['city_no'], r['city']): r for r in predicted}
    counts = Counter()
    for row in reviewed:
        original = model[row['city_no'], row['city']]
        final = row['reviewed_prototype']
        assert original == row['model_prototype']
        assert row['classification_changed'] == str(original != final).lower()
        counts[final] += 1
    summary = rows('data/classification_counts.csv')
    assert counts == {r['prototype']: int(r['human_reviewed_cases']) for r in summary}
    assert Counter(model.values()) == {r['prototype']: int(r['model_cases']) for r in summary}
    for row in summary:
        assert row['human_reviewed_share_pct'] == f"{100 * counts[row['prototype']] / 44:.2f}"

    coverage = json.loads((ROOT / 'outputs/coverage_acceptance.json').read_text())
    assert set(coverage) == {city for _, city in model}
    assert [sum(r[key] for r in coverage.values()) for key in
            ('document_count','window_count','covered_chars')] == [155, 266, 6832885]
    scenarios = rows('nanaimo_sensitivity/scenario_results.csv')
    assert [int(r['retained_documents']) for r in scenarios] == [9, 8, 7, 6, 5]
    assert {r['T_primary'] for r in scenarios} == {'strategic_governance'}
    print('Archive integrity and the 44-case review crosswalk passed.')
    print('Human-reviewed counts:', dict(counts))
    print('Nanaimo: baseline and four removal scenarios verified.')


if __name__ == '__main__':
    main()
