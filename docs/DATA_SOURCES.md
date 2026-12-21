# Data sources

Raw datasets are never committed. `make download` fetches them into `data/raw/`
(git-ignored) from pinned URLs and verifies every file against the SHA-256 recorded in a
committed manifest (`src/hadith_check/ingest/manifests/`).

Every stored text and grade row keeps its own provenance: `source`, `edition`,
`version`, `license`, `url`, `upstream_id` and `retrieved_at`.

A new source is added only after (1) a license review is written here and (2) the
project owner approves it.

## In use (v0.1)

Both v0.1 sources are ingested by `make ingest`: 40,094 hadiths, 146,849 text rows and
75,776 grade rows.

### fawazahmed0/hadith-api

| | |
|---|---|
| Homepage | https://github.com/fawazahmed0/hadith-api |
| License | Unlicense (public domain dedication); `LICENSE` file pinned in the manifest |
| Version | git commit `df57907be35291c91ad6a6691180e22ca9920784` (branch `1`) |
| Fetched from | `https://raw.githubusercontent.com/fawazahmed0/hadith-api/<commit>/...` |
| Public per-hadith link | `https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@<commit>/editions/<edition>/<n>.json` |
| Manifest | `src/hadith_check/ingest/manifests/hadith-api.json` (41 files, ~145 MB) |
| Status | **Ingested** (M1) |

Editions used: for each collection, the Arabic edition with diacritics (`ara-<c>`), the
Arabic edition without diacritics (`ara-<c>1`, "Diacritics removed for easier
searching"), and the Turkish (`tur-<c>`) and English (`eng-<c>`) editions where they
exist.

| Collection | Hadiths | Turkish | English translator (as stated) | Grades in data |
|---|---:|---|---|---|
| Sahih al-Bukhari (`bukhari`) | 7,589 | yes | Muhsin Khan | none |
| Sahih Muslim (`muslim`) | 7,563 | yes | Abdul Hamid Siddiqui | none |
| Sunan Abu Dawud (`abudawud`) | 5,274 | yes | not stated | Al-Albani, Muhammad Muhyi Al-Din Abdul Hamid, Shuaib Al Arnaut, Zubair Ali Zai |
| Jami at-Tirmidhi (`tirmidhi`) | 3,998 | yes | not stated | Ahmad Muhammad Shakir, Al-Albani, Bashar Awad Maarouf, Zubair Ali Zai |
| Sunan an-Nasa'i (`nasai`) | 5,765 | mostly empty (5,136 blank) | not stated | Abu Ghuddah, Al-Albani, Zubair Ali Zai |
| Sunan Ibn Majah (`ibnmajah`) | 4,343 | yes | not stated | Al-Albani, Muhammad Fouad Abd al-Baqi, Shuaib Al Arnaut, Zubair Ali Zai |
| Muwatta Malik (`malik`) | 1,858 | yes | not stated | Salim al-Hilali |
| Forty Hadith of an-Nawawi (`nawawi`) | 42 | yes | Imam Nawawi (per source) | none |
| Forty Hadith Qudsi (`qudsi`) | 40 | no | not stated | none |
| Forty Hadith of Shah Waliullah Dehlawi (`dehlawi`) | 40 | no | Shah Waliullah Dehlawi (per source) | none |

Totals after `make ingest`: 36,512 hadiths, 138,789 text rows, 67,716 grade rows.

Notes from the data audit:
- Hadith numbers are aligned across all editions of a collection (checked for every
  collection), so the Arabic text and its translations are linked by number.
- Grades are identical across editions; they are read from the standard Arabic edition.
  Any edition whose grades differ would be stored separately, never merged.
- Grades are recorded in English transliteration (e.g. `Sahih`, `Hasan`,
  `Sahih Lighairihi`, `Daif`) and are displayed verbatim. See
  `docs/RELIGIOUS_REVIEW.md` (Q2).
- Some hadiths have empty text in some editions (e.g. 203 in Sahih Muslim, where the
  text continues in the next entry); empty texts are not stored.
- Turkish translator names are not stated in the source; replies will credit the
  source edition instead (see `docs/RELIGIOUS_REVIEW.md`, Q3).
- The Turkish texts sometimes include a trailing editorial note such as
  "Diğer tahric: ...". It is part of the source text and is shown as is.

### HadeethEnc — Encyclopedia of Translated Prophetic Hadiths

| | |
|---|---|
| Homepage | https://hadeethenc.com/ |
| Terms | "Terms and Policies" on https://hadeethenc.com/en/home (read 2026-12-19) |
| Versions | Arabic `v1.8.0` (2026-10-14), Turkish `v1.71.0` (2026-09-20), English `v1.25.0` (2026-05-10) |
| Fetched from | `https://hadeethenc.com/downloads/csv/HadeethEnc.com_<lang>-v<version>.csv` |
| Manifest | `src/hadith_check/ingest/manifests/hadeethenc.json` (3 files, ~31 MB) |
| Status | **Ingested** (M1): 3,582 hadiths, 8,060 texts (AR 3,582, TR 2,150, EN 2,328) |

Terms, verbatim from the site (downloading the files indicates acceptance):

> Contents of the translations can be downloaded and republished under the following terms:
> 1. No modification, addition, or deletion of the content.
> 2. Clearly refer to the publisher and source (HadeethEnc.com).
> 3. Mention the version number when republishing the translation.
> 4. Keep the translation version information inside the document.
> 5. Notify the source (HadeethEnc.com) of any note on the translation.
> 6. Update translations according to the latest version issued by the source.
> 7. Do not include inappropriate advertisements when displaying the content.

How we comply:
1. Texts, grades and takhrij lines are stored and shown verbatim. Normalized search fields
   are internal and never shown.
2. Every reply that shows HadeethEnc content credits "HadeethEnc.com" with a link to the
   hadith's full entry; `/sources` credits it too.
3. and 4. Every text and grade row stores the version read from the file's own header
   (e.g. `v1.71.0`), and replies show it next to the credit.
5. Translation issues reported to us are forwarded to HadeethEnc (see `CONTRIBUTING.md`, M6).
6. `make check-updates` asks HadeethEnc's version checker. A daily workflow
   (`.github/workflows/data-updates.yml`) opens an issue labelled `data-update` when a
   newer version exists (and fails when the check itself cannot run). Then re-run
   `scripts/pin_hadeethenc.py` and follow `docs/RUNBOOK.md`, "Rebuild the index".
7. The bot shows no advertisements at all.

Only the fields we use are stored: `hadith_text`, `grade`, `takhrij`, `link` (with
`id`). The explanations, benefits and word meanings are not stored.

Grading: each entry has one grade published by HadeethEnc itself. No individual grader
is named, so the grader is recorded as "HadeethEnc.com" (see `RELIGIOUS_REVIEW.md`, Q7).
Some grade texts name a scholar inside them (e.g. "قال النووي: حديث حسن"); they are kept
verbatim.

Display (decided by the owner, 2026-12-21): every check is answered in **one** Telegram
message (4,096 characters at most). A HadeethEnc text is never shortened (term 1): it is
shown whole when it fits, otherwise the reply shows, instead of the text, a line saying
it is too long to show here, with the credit, the version and a link to the full entry.
For Turkish and English users, hadith-api's own translation is shown when it exists;
HadeethEnc's translation is shown, unchanged and credited, when it is the only one.
50 HadeethEnc texts are longer than 3,500 characters (the longest is 18,208). Before
launch the owner asks HadeethEnc to confirm this display.

Linking: 1,329 HadeethEnc entries have exactly the same normalized Arabic matn as a
hadith-api entry and share its `cluster_id`. Near-duplicates are left to retrieval (M2).

## Later (each needs a license review here and the owner's approval)

| Source | License | Notes |
|---|---|---|
| Open-Hadith-Data | ODbL (share-alike) | Share-alike obligations on derived databases must be reviewed. |
| Hadith Knowledge Graph | CC BY 4.0 | Attribution required. |
| MAHADDAT | not yet verified | Evaluation use only, and only if its license allows. |
| Sunnah.com API | API terms | Needs an API key. |
| Dorar.net API | API terms | Only after written approval. Disabled by default. Server-side key, ≤ 24 h performance cache, no bulk storage, never alter or shorten rulings, visible clickable credit "Dorar.net (Al-Durar Al-Saniyyah)", < 60 requests/minute, purge cache if access ends. |
