# Real forwarded messages (hand-labelled)

The synthetic sets in `eval/datasets/` measure the system on texts made from the corpus.
This folder measures it on **real messages** that people forward. Its results are
always reported **separately** from the synthetic ones.

## What is committed, and what never is

| path | in git? | what |
|---|---|---|
| `README.md`, `template.csv`, `score.py` | yes | how to label, the CSV format, the scoring script |
| `results/` | yes | aggregate numbers only (`make eval-real`) |
| `private/` | **never** | the real messages (`messages.csv`) and screenshots (`images/`) |

`.gitignore` ignores everything in `eval/real/` except the files above, so a new file
here stays local unless it is added to that list on purpose. gitleaks also runs on
every commit.

## Collecting messages

- Only use messages you received yourself or that someone gave you **for this
  purpose**. Do not collect from groups you are not a member of.
- Before labelling, remove names, phone numbers, links to people's profiles and anything
  else that identifies a person. Keep the hadith text exactly as received (typos,
  missing diacritics and added phrases are what we want to measure).
- Screenshots: crop out names and profile pictures. Images stay in `private/images/`.

## Labelling

Copy `template.csv` to `private/messages.csv` and add one row per message (the
`example-*` rows are skipped):

| column | value |
|---|---|
| `id` | any unique id, e.g. `r0001` |
| `collected_on` | `YYYY-MM-DD` |
| `channel` | `whatsapp`, `telegram`, `instagram`, ... |
| `lang` | `ar`, `tr` or `en` (the language of the message) |
| `match_type` | `exact`, `partial`, `reworded` (paraphrase), `merged` (several hadiths), `variant` (another wording of a hadith we have), `translated`, `misattributed` (a real hadith attributed to the wrong source), `not_in_corpus`, `not_hadith` |
| `gold_hadith_ids` | the matching hadith keys, `;`-separated, e.g. `hadith-api:bukhari:1;hadith-api:muslim:1907a`; every acceptable source; empty for `not_in_corpus` and `not_hadith` |
| `input_text` | the message text, **or** leave empty and give `image_file` |
| `image_file` | file name in `private/images/` |
| `notes` | free text for the labeller (not used in scoring) |

Find hadith keys with the bot's API (`/v1/hadith/{key}`) or in the database
(`hadiths.key`). A label is a scholarly judgement: when unsure whether a message is a
hadith in our collections, ask a qualified person and write the answer in `notes`; do
not guess.

## Scoring

```bash
uv run python eval/real/score.py --check   # validate the labels only
make eval-real                             # score (needs the database and the index)
```

The script runs every message through the installed pipeline (the same decision as the
bot; screenshots through the same OCR and low-confidence rule) and writes
`results/<date>.{md,json}` with recall, FOUND precision, coverage, the FOUND rate on
not-in-corpus messages, and latency, overall and by type and language.
