from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
from pathlib import Path

from data_loader import build_city_bundles
from openai_agents import LLMAgentRunner

FIELDS = ['city_no', 'city', 'n_docs', 'n_high', 'n_medium', 'n_supplementary',
          'n_excluded', 'U_primary', 'U_secondary', 'U_summary', 'E_primary',
          'E_secondary', 'E_summary', 'P_primary', 'P_secondary', 'P_summary',
          'O_primary', 'O_secondary', 'O_summary', 'I_primary', 'I_secondary',
          'I_summary', 'T_primary', 'T_candidate', 'T_status', 'T_secondary',
          'T_flags', 'T_summary', 'boundary', 'coding_confidence', 'risk', 'audit_reasons']
DIMENSIONS = {'U': 'rq1_framework_use', 'E': 'rq2_governance_entry',
              'P': 'rq3_normative_orientation', 'O': 'rq4_outward_responsibility',
              'I': 'institutional_depth', 'T': 'rq5_governance_prototype'}
CODES = {
    'U': {'vision', 'diagnostic', 'participatory', 'strategic', 'monitoring'},
    'E': {'top_down', 'bottom_up', 'collaborative', 'externally_introduced'},
    'P': {'social_foundation', 'ecological_ceiling', 'balanced_integrative'},
    'O': {'local_inward_focus', 'supply_chain_extension', 'global_responsibility'},
    'I': {'narrative_advocacy', 'project_pilot', 'stable_embedding'},
    'T': {'strategic_governance', 'community_experimentation', 'justice_reform', 'global_responsibility'},
}
ALIASES = {'social_foundation_oriented': 'social_foundation',
           'ecological_ceiling_oriented': 'ecological_ceiling',
           'institutional_governance': 'stable_embedding',
           'community_experimental': 'community_experimentation',
           'equity_reform': 'justice_reform'}


def canonical_code(value, dimension):
    if not value:
        return ''
    normalized = str(value).strip().lower().replace('-', '_').replace('/', '_').replace(' ', '_')
    normalized = ALIASES.get(normalized, normalized)
    if normalized in {'insufficient_evidence','unclear','unknown','not_determined'}:
        return 'insufficient_evidence'
    if normalized not in CODES[dimension]:
        raise ValueError(f'Invalid {dimension} code: {value}')
    return normalized


def flatten_result(result, bundle, city_no):
    row = dict.fromkeys(FIELDS, '')
    row.update(city_no=city_no, city=bundle.city, n_docs=len(bundle.documents))
    # Source-authority tiers in the supplied registry: A / B / C,D.
    weights = [d.get('document_weight', '').upper() for d in bundle.documents]
    if any(w not in {'A', 'B', 'C', 'D'} for w in weights):
        raise ValueError(f'Unknown registry weight for {bundle.city}')
    row.update(n_high=weights.count('A'), n_medium=weights.count('B'),
               n_supplementary=weights.count('C') + weights.count('D'), n_excluded=0)
    confidence = []
    for prefix, key in DIMENSIONS.items():
        value = result[key]
        row[prefix + '_primary'] = canonical_code(value['primary'], prefix)
        row[prefix + '_secondary'] = canonical_code(value.get('secondary'), prefix)
        evidence = '\n'.join(f"{e['document_title']}: {e['quote_or_paraphrase']}"
                             for e in value.get('evidence', []))
        row[prefix + '_summary'] = '\n'.join(x for x in [value['rationale'], evidence] if x)
        confidence.append(float(value['confidence']))
    needs_review = (result['audit_flag'] != 'confirmed' or min(confidence) < 0.65 or
                    any(row[p + '_primary'] == 'insufficient_evidence' for p in DIMENSIONS))
    row.update(T_candidate=row['T_primary'],
               T_status='review_required' if needs_review else 'provisional',
               T_flags=result.get('boundary_case_note') or '',
               boundary=bool(result['boundary_case']),
               coding_confidence='high' if min(confidence) >= 0.85 else 'medium' if min(confidence) >= 0.65 else 'low',
               risk='high' if needs_review or result['boundary_case'] else 'low',
               audit_reasons=result.get('researcher_review_reason') or '')
    return row


def write_results(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8-sig') as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description='Code document windows and write one AI_Predicted_Results.csv.')
    parser.add_argument('--document-registry', type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--corpus-text', type=Path)
    source.add_argument('--city-text-dir', type=Path)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'AI_Predicted_Results.csv')
    parser.add_argument('--model', default='gpt-6.1-sol')
    parser.add_argument('--window-chars', type=int, default=45000)
    parser.add_argument('--overlap-chars', type=int, default=1000)
    parser.add_argument('--max-output-tokens', type=int, default=6000)
    parser.add_argument('--synthesis-chars', type=int, default=45000)
    parser.add_argument('--check-only', action='store_true', help='Validate coverage; print counts without writing files.')
    args = parser.parse_args()
    if args.window_chars > 45000:
        parser.error('--window-chars must be <= 45000')
    input_paths = [x.resolve() for x in [args.document_registry, args.corpus_text] if x]
    if args.output.resolve() in input_paths or (args.city_text_dir and args.output.resolve().is_relative_to(args.city_text_dir.resolve())):
        parser.error('Output must not overwrite source inputs.')
    bundles = build_city_bundles(args.document_registry, args.corpus_text, args.city_text_dir)
    runner = LLMAgentRunner(model=args.model, dry_run=args.check_only,
                            max_output_tokens=args.max_output_tokens,
                            window_chars=args.window_chars, overlap_chars=args.overlap_chars,
                            synthesis_chars=args.synthesis_chars)
    rows = []
    documents = windows = covered = 0
    for index, bundle in enumerate(bundles, 1):
        result = runner.code_city(bundle)
        info = result['_processing']
        documents += info['document_count']
        windows += info['window_count']
        covered += info['covered_chars']
        if not args.check_only:
            rows.append(flatten_result(result, bundle, bundle.documents[0].get('city_id') or index))
        print(f'{index}/{len(bundles)} {bundle.city}', flush=True)
    print(f'cities={len(bundles)}, documents={documents}, windows={windows}, covered_chars={covered}')
    if not args.check_only:
        write_results(args.output, rows)
        print(f'Wrote {args.output}')


if __name__ == '__main__':
    main()
