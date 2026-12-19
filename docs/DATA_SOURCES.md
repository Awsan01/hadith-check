# Data sources

Raw datasets are never committed. `make download` fetches them into `data/raw/`
(git-ignored) from pinned URLs and verifies every file against the SHA-256 recorded in a
committed manifest (`src/hadith_check/ingest/manifests/`).

Every stored text and grade row keeps its own provenance: `source`, `edition`,
`version`, `license`, `url`, `upstream_id` and `retrieved_at`.

A new source is added only after (1) a license review is written here and (2) the
project owner approves it.

## In use (v0.1)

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

## Pending

### HadeethEnc — Encyclopedia of Translated Prophetic Hadiths

| | |
|---|---|
| Homepage | https://hadeethenc.com/ |
| Languages | Arabic, Turkish, English (and more) |
| Status | **Approved for v0.1 by the owner; terms review pending** |

Requirements already known from the project brief: do not modify the text, credit
HadeethEnc visibly, and mention the version number. The terms page has not been read yet
because `hadeethenc.com` is not reachable from the development environment. Before
ingesting, record here: the exact terms text (link + date read), whether bulk download
via its API is allowed, the version identifier to cite, and how gradings are attributed.
If the terms are unclear for this use, ask the owner.

## Later (each needs a license review here and the owner's approval)

| Source | License | Notes |
|---|---|---|
| Open-Hadith-Data | ODbL (share-alike) | Share-alike obligations on derived databases must be reviewed. |
| Hadith Knowledge Graph | CC BY 4.0 | Attribution required. |
| MAHADDAT | not yet verified | Evaluation use only, and only if its license allows. |
| Sunnah.com API | API terms | Needs an API key. |
| Dorar.net API | API terms | Only after written approval. Disabled by default. Server-side key, ≤ 24 h performance cache, no bulk storage, never alter or shorten rulings, visible clickable credit "Dorar.net (Al-Durar Al-Saniyyah)", < 60 requests/minute, purge cache if access ends. |
