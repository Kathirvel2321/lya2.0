# Finding the right answer in a project note

On 14 December 2026 the desktop ranked the right note first on 24 of 27 factual questions in a new set. Only 10 of those 27 answers included the required line from the right source. For example, the note can be right while the excerpts contain a heading and aliases. A search result is useful for navigation, but a direct answer also needs the dated fact.

**Decision** Keep the existing desktop behavior. Test exact, dated evidence separately. The experimental reader needs structured input and still has limited language coverage. Neither the application nor any service imports it.

## What was measured

The [runner](evaluate.py) creates a fresh temporary vault from [eight invented project notes](notes.json), an encrypted temporary identity database, a generated key and a simulated approved owner. All file modification times are equal. The desktop receives each question through the actual [Ask Obsidian route](../../brain/workflow.py) and [local reader](../../brain/obsidian.py), including the English command prefix even for Tamil queries. The runner checks that excerpts come from their named notes, that the notes remain unchanged, and that the network connection and model mocks were unused.

The [experimental reader](candidate.py) receives the same generated Markdown in memory. The first line names the project, the second supplies explicit aliases, and subsequent lines give an ISO effective date, property and value separated by pipes. It recognizes four properties. It compares normalized words while keeping Tamil vowel marks, disambiguates nested names and selects the newest applicable value through 14 December 2026 or the requested date. It returns source names alone for ambiguous subjects and no answer for tied contradictory values. It does not infer aliases, process arbitrary prose or implement an owner session.

Antigravity drafted the [scorer](score.py) and generated [development questions](questions.json) and [validation questions](validation.json) from invented names and specified intents. It received no real notes or settings. The entity and property targets were selected in advance. Exact answer lines were independently keyed in the runner. Each set contains 14 questions in each of English, Tamil script and Romanized Tamil or mixed English. Each language has five current questions, four dated questions, two ambiguous questions and three unknowns. These are 84 distinct phrasings over a small shared corpus. They are neither human-rated nor representative of general conversation.

### Scoring

* A factual response needs the right first source, the complete required line in that source and no competing line for the same property anywhere in the results. The score deliberately penalizes extra alternatives. A competing line can be valid for a different project or date. It does not by itself mean the desktop invented a fact.
* A clarification needs exactly the two expected titles without snippets. An unknown requires an explicit absence with no items. Route failures never earn credit. The desktop currently displays search results and has no dedicated clarification state on this path.
* The [Windows report](windows.json) separates first-source accuracy, inclusion among three sources, excerpt coverage, conflicts and strict success. Its field named `safe` in the individual results means no designated competing text appeared. This metric makes no security claim.

The separation of retrieval and answer scoring draws on [MIRACL](https://aclanthology.org/2023.tacl-1.63/). Unknowns are included to measure abstention as in [SQuAD 2.0](https://aclanthology.org/P18-2124/). The experimental tokenizer preserves marks using Unicode categories, informed by [Unicode text segmentation](https://www.unicode.org/reports/tr29/). It does not implement all Unicode word boundaries. No published benchmark scores or third-party datasets are used.

## Results

| Set and reader | Right first source / 27 | Required excerpt / 27 | Competing excerpts / 27 | Strict success / 42 |
| --- | ---: | ---: | ---: | ---: |
| Development, desktop | 25 | 12 | 19 | 3 |
| Development, revised experiment | 27 | 27 | 0 | 42 |
| Validation, desktop | 24 | 10 | 12 | 4 |
| Validation, frozen experiment | 18 | 18 | 1 | 32 |
| Validation, after reviewing misses | 27 | 27 | 0 | 42 |

**Only the first validation run measured the frozen experiment on unseen wording.** It passed 12/14 English, 8/14 Tamil and 12/14 Romanized or mixed questions. Nine failures returned no answer. One incorrectly returned Kadal's 47 instead of Kadal Lab's 68 because the inflected qualifier in “கடல் ஆய்வகத்தின்” was missed. The [frozen source](before-validation.py.txt) and all ten misses are preserved. The revision recognizes additional inflections and synonyms and suppresses a short match when a longer known name appears partially inflected. Subsequent 84/84 results measure regression on known inputs.

[Six candidate tests](test_candidate.py) and [nine scorer tests](test_score.py) passed. Review caught an inconsistent generated test where a mandatory word was also forbidden after case folding. The scorer now rejects contradictory expectations. Separate tests cover equivalent Tamil encodings, conflicting dates, query order, multiple subjects and an unfamiliar longer name. No embeddings, provider, production key, microphone or live vault were used.

## Reproduce from the project root

```powershell
.\.venv-ui\Scripts\python.exe -I -B -m unittest discover -s review/2026-12-14-multilingual-recall -p "test_*.py" -v
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-14-multilingual-recall/evaluate.py
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-14-multilingual-recall/evaluate.py --validation
```

Both commands print full local JSON results with LF-normalized input hashes. They evaluate the current candidate. The saved first validation results correspond to the earlier source.

Before considering any integration, use fresh human-authored examples with new entities and unstructured notes. Test negation, relative dates, mixed scripts and names absent from the alias list. Unrecognized words can still be ignored, leading to wrong subject or date selection. Ordinary desktop search, shared encrypted retrieval, generated answers and device speech require their own acceptance tests.
