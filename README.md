# Hadith Check · تحقّق من الحديث · Hadis Kontrol

[![CI](https://github.com/Awsan01/hadith-check/actions/workflows/ci.yml/badge.svg)](https://github.com/Awsan01/hadith-check/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

> **Status:** early development (v0.1 in progress). The bot is not live yet.

An open-source Telegram bot (`@hadithcheck`) that checks hadiths people forward.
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

See [`docs/PLAN.md`](docs/PLAN.md) for the roadmap.

## Data sources

v0.1 uses [fawazahmed0/hadith-api](https://github.com/fawazahmed0/hadith-api) (Unlicense)
and [HadeethEnc](https://hadeethenc.com/) (the Encyclopedia of Translated Prophetic
Hadiths). Details and credits will be in `docs/DATA_SOURCES.md`.

## License

Code: [Apache-2.0](LICENSE). Hadith data keeps its own license; see the data sources doc.
