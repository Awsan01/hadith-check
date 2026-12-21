# Hadith Check · تحقّق من الحديث · Hadis Kontrol

[![CI](https://github.com/Awsan01/hadith-check/actions/workflows/ci.yml/badge.svg)](https://github.com/Awsan01/hadith-check/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

> **Status: beta (v0.1).** This is an early version: results can be wrong or incomplete.
> It is a search tool, not a fatwa; please check anything important with a qualified
> scholar. The bot is not live yet.
> Website: https://awsan01.github.io/hadith-check/ · Bot: [@CheckHadithBot](https://t.me/CheckHadithBot)

An open-source Telegram bot (`@CheckHadithBot`) that checks hadiths people forward.
Send it a message or a screenshot in Arabic, Turkish or English. It searches trusted
collections and replies with the source, the scholars' gradings exactly as recorded, a
published translation when one exists, and links to the source.

**Retrieve, never generate.** This is a search engine over verified data. No AI language
model writes any part of the answer. If nothing matches, the bot says so honestly:
*not found in the collections we search*. That never means "fabricated".

*This is a search result, not a fatwa.*

---

## العربية

بوت تيليجرام مفتوح المصدر يتحقّق من الأحاديث المتداولة. أرسل إليه رسالة أو صورة باللغة
العربية أو التركية أو الإنجليزية، فيبحث في مجموعات حديثية موثوقة ويعرض المصدر ورقم
الحديث وأحكام العلماء كما وردت مع أسماء قائليها، وترجمة منشورة إن وُجدت، وروابط المصدر.
البوت يسترجع النصوص ولا يولّدها. إذا لم يجد الحديث فلا يعني ذلك أنه موضوع؛ اسأل عالمًا
مختصًّا. *هذه نتيجة بحث، وليست فتوى.*

## Türkçe

İletilen hadisleri kontrol eden açık kaynaklı bir Telegram botu. Arapça, Türkçe veya
İngilizce bir mesaj ya da ekran görüntüsü gönderin; bot güvenilir hadis kaynaklarında arama
yapar ve kaynağı, hadis numarasını, âlimlerin hükümlerini kayıtlı olduğu şekliyle ve
hükmü verenlerin adlarıyla, varsa yayımlanmış bir tercümeyi ve kaynak bağlantılarını
gösterir. Bot metin üretmez, yalnızca bulur. Bulunamaması, hadisin uydurma olduğu anlamına
gelmez; bir âlime danışın. *Bu bir arama sonucudur, fetva değildir.*

---

## How it works

1. A message (or the text read from a screenshot by Tesseract OCR) is split into
   possible hadith segments.
2. Each segment is searched three ways: by meaning (bge-m3 dense vectors), by rare words
   (bge-m3 sparse weights) and by spelling (character trigrams). The rankings are fused.
3. A decision calibrated on a held-out dev set says **FOUND** (one clear match),
   **CLOSEST** (possible matches; please compare) or **NOT_FOUND**. When other
   collections have a near-identical wording of the match, a FOUND reply lists them as
   "similar wording also in", each with its own number and gradings.
4. The reply (one message) shows the source text verbatim, every grading with its
   grader, a credited published translation, links, and the safety lines. For a
   screenshot it also shows the text that was read; when the image is hard to read, it
   asks for the text instead of guessing.

More: [architecture](docs/ARCHITECTURE.md) · [data sources](docs/DATA_SOURCES.md) ·
[evaluation reports](eval/reports/) · [privacy](PRIVACY.md) ·
[open questions for scholars](docs/RELIGIOUS_REVIEW.md) · [runbook](docs/RUNBOOK.md) ·
[roadmap](docs/PLAN.md)

## Development

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --all-extras
uv run pre-commit install
make check
```

Run locally (PostgreSQL with pgvector and pg_trgm; settings in `.env`, see
`.env.example`):

```bash
make ingest          # download pinned sources, migrate, load
make index           # embed with bge-m3 and load the index (hours on CPU; see the Kaggle notebook)
uv run python -m hadith_check.api    # internal API on :8000
uv run python -m hadith_check.bot    # Telegram bot (long polling)
```

Production runs with Docker Compose (`deploy/`); see the [runbook](docs/RUNBOOK.md).
Contributions are welcome: please read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## Data sources and credits

- [fawazahmed0/hadith-api](https://github.com/fawazahmed0/hadith-api) (Unlicense), pinned
  to a commit: the six books, Muwatta Malik and three forty-hadith collections.
- [HadeethEnc.com](https://hadeethenc.com/), the Encyclopedia of Translated Prophetic
  Hadiths (Arabic, Turkish, English), shown unmodified with its version.
- Search model: [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) (MIT). OCR:
  [Tesseract](https://github.com/tesseract-ocr/tesseract) (Apache-2.0).

Details, versions and terms: [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md).

## Citing

See [`CITATION.cff`](CITATION.cff).

## License

Code: [Apache-2.0](LICENSE). Hadith data keeps its own license; see the data sources doc.
