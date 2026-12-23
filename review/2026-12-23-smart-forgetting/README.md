# What LYA keeps and what she forgets

Spoken "remember that ..." notes used to end after 90 days, whatever they said. A sister's birthday and a parking spot were treated the same. LYA now decides from the note itself and says the decision aloud.

## How it decides

1. "Always", "forever", "for two weeks" or "until Friday" from the owner wins.
2. Birthdays, allergies, routines, phone numbers and new addresses are kept.
3. A coming date marks an event. It ends a week after the last date in the note. In "I moved here this week" the date is in the past, so the note is kept.
4. Clear undated cases have rules: to-dos last 90 days; "I left my keys on the table" and "right now" last 7 days. Documents, valuables and standing instructions are kept.
5. For other notes, a table of word weights estimates whether the note is lasting. An undated note ends only if the table puts the chance that it is lasting below 5%.

Rules and table: [`brain/retention.py`](../../brain/retention.py), [`brain/retention_model.json`](../../brain/retention_model.json).

## Training

[`tools/retention_examples.txt`](../../tools/retention_examples.txt) holds invented sentence patterns that make 1,722 sentences. Add a line there and run this to train again. It needs `numpy`, takes a few seconds and uses no network or saved notes.

```bash
python tools/train_retention.py
```

## Results

Practice sets 1 to 3 were each written before scoring, then used to find and fix mistakes. [`final.txt`](final.txt) was written after the rules and training were finished, scored once and not used for changes.

| Sentences | Lasting facts kept | Dated events recognized | Undated passing notes given an end |
| --- | --- | --- | --- |
| Final check (56) | 30 of 30 | 8 of 10 | 9 of 16 |

- Every mistake in the final check kept a note too long. None deleted a lasting fact.
- Thirty sentences cannot prove a zero error rate. The real rate could still be up to about 10%. This is why LYA says how long she will keep each note.
- On its first scoring, practice set 3 lost 1 of 30 lasting facts, "I am not comfortable speaking on stage". The word table was trusted too much. Step 4 and the 5% limit came from that.

```bash
python review/2026-12-23-smart-forgetting/evaluate.py review/2026-12-23-smart-forgetting/final.txt
```

## Limits

- All sentences were written by the developer in English. Tamil and Tamil-English notes are mostly unknown words, so they are kept.
- LYA does not learn from corrections. "Keep it forever" changes that note only.
- Festivals such as Diwali have no known date here, so those notes stay for about a year.
- The owner's Windows laptop, voice and real notes were not used.
