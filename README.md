# Supplementary data and code for the Doughnut Cities study

This archive documents the 44-case analysis of Doughnut Economics in urban governance. It contains the revised policy corpus, the original model predictions, the researcher-reviewed governance archetypes, and the Nanaimo document-removal experiment. The model run was completed on 25 November 2026 using a third-party Responses API that returned the model identifier `gpt-6.1-sol`.

## Files

| Path | Contents |
|---|---|
| [Researcher-reviewed results](data/Final_Results_After_Human_Review.csv) | One row per case with the original prediction, final reviewed archetype, and review rationale and source excerpt where recorded. |
| [Classification counts](data/classification_counts.csv) | Model and researcher-reviewed counts for each archetype. Reviewed percentages use 44 cases as the denominator. |
| [Original model results](outputs/AI_Predicted_Results.csv) | Model codes, rationale and evidence summaries for each case. |
| [Corpus registry](inputs/document_registry.csv) and [registration audit](inputs/registration_audit.json) | The registry used in the 44-case run and the provenance of evidence-tier assignments. City texts and the source supplementary document are in `inputs/`. |
| `outputs/cities/` and `outputs/requests/` | Case-level input snapshots, window and synthesis results, API request bodies, terminal responses and recorded errors. The archive excludes streaming event traces. |
| [Nanaimo scenario results](nanaimo_sensitivity/scenario_results.csv) | Full baseline and four cumulative document removals, with the corresponding corpus slices and request archives in the same directory. |
| `code/` and `nanaimo_sensitivity/code/` | Corpus extraction, prompts, response schema, model runners, tests and offline verification scripts. |
| [SHA256SUMS.txt](SHA256SUMS.txt) | SHA-256 checksums for the distributed files. |

## Using the data

Join the model and review tables on `city_no` and `city`. Use `reviewed_prototype` for the researcher-reviewed governance archetype and `T_primary` for the original prediction.

| Governance archetype | Model prediction | Researcher review |
|---|---:|---:|
| Strategic governance | 38 | 27 |
| Community experimentation | 4 | 3 |
| Equity reform | 1 | 7 |
| Global responsibility | 1 | 7 |
| Total | 44 | 44 |

The field `classification_changed` compares the two labels. All cases have a reviewed archetype. The 12 changed cases have recorded reasons and source excerpts. Empty review text fields reflect the returned review table. Review excerpts are reproduced as recorded and may combine passages. The value `justice_reform` denotes equity reform.

In the model matrix, the prefixes `U`, `E`, `P`, `O`, `I` and `T` denote framework use, governance entry, normative orientation, outward responsibility, institutional depth and governance archetype, respectively. The suffixes `_primary`, `_secondary` and `_summary` identify the principal code, optional additional code, and model rationale with supporting evidence. Model audit flags and confidence fields record the state of the automated output. The supplied human review covers the governance archetype.

## Model workflow and corpus

The archived run used 44 case bundles, 155 registry entries and 266 processing windows. The code applies a predefined codebook to the text and registry metadata for each window, checks that returned quotations occur in the source text, and synthesizes the window-level reports into a city-level result. The runner uses a maximum window of 45,000 characters with 1,000 characters of overlap, a temperature of 0 and a maximum output of 6,000 tokens per call. The registration audit identifies 22 evidence-tier assignments as provisional.

In the 44-case registry, the text of *City Plan: Nanaimo ReImagined* was included within the preceding registered section. The sensitivity analysis restores it as an independent entry, giving Nanaimo a nine-document baseline for that experiment.

The four sensitivity scenarios sequentially remove *A Doughnut-Shaped Recovery for Greater Victoria*, *The Nanaimo City Doughnut*, *City Plan: Nanaimo ReImagined*, and the June 2023 PDF of *Integrated Action Plan*. All five runs returned strategic governance as the primary archetype. Outward-responsibility codes varied. The result applies to Nanaimo and these four document subsets.

## Offline verification

Use Python 3.11 or newer from the extracted archive root. The commands below use the standard library and make no API calls. They check file integrity, reconstruct the original model matrix from the archived case results, reconcile the review counts, and verify corpus coverage and the sensitivity results.

```sh
python code/verify_release.py
python -m unittest discover -s code/tests -v
python code/pipeline.py --document-registry inputs/document_registry.csv --city-text-dir inputs/cities --check-only
python nanaimo_sensitivity/code/summarize.py
```

To rebuild the city text files, registry and registration audit, run `python code/prepare_inputs.py` in a separate extracted copy. This command rewrites the input files and records the source path in the generated manifest.

## Running the model again

The archived runs used Python 3.12.7. Install the pinned packages with `python -m pip install -r code/requirements.txt`. Set `OPENAI_API_KEY` and `OPENAI_BASE_URL` for a Responses API endpoint serving `gpt-6.1-sol`. Supply both values through your local environment. The archive does not contain API endpoint URLs or credentials. API calls require provider access and may incur charges.

```sh
python code/run_logged.py --model gpt-6.1-sol --workers 8 --output-dir new_run
```

For a fresh Nanaimo run, copy `nanaimo_sensitivity/code/` and `nanaimo_sensitivity/source/` into a new directory and run `python code/run_sensitivity.py` from that directory. Run `python code/summarize.py` to verify the generated scenario archive. The supplied runners use streaming and retain validated responses for resumption. The original full run used both streaming and non-streaming transport across resumptions. A fresh API run may produce different model outputs.

The documentation, code and data labels are in English. Original policy materials and quoted evidence retain their source languages.
