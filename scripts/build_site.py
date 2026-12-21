"""Build the landing page (site/) in Arabic, Turkish and English from one template.

Usage: uv run python scripts/build_site.py
tests/test_site.py fails if the committed pages are out of date.

The example reply is real data, copied verbatim from the hadith-api fixture (Sunan Abi
Dawud 2), exactly as the bot shows it. Interface text on the page is the maintainer's
translation and is listed for native review like the bot strings.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
FIXTURE = ROOT / "tests" / "fixtures" / "hadith-api" / "editions"
BOT_URL = "https://t.me/CheckHadithBot"
REPO = "https://github.com/Awsan01/hadith-check"
LANG_NAMES = {"ar": "العربية", "tr": "Türkçe", "en": "English"}

T: dict[str, dict[str, str]] = {
    "en": {
        "title": "Hadith Check: check forwarded hadiths against trusted collections",
        "name": "Hadith Check",
        "tagline": "Got a hadith in a forwarded message? Check it before you share it.",
        "lead": "Hadith Check is a free Telegram bot. Send or forward a hadith, as text or as a screenshot, in Arabic, Turkish or English. It searches trusted collections and shows the source, the scholars' gradings exactly as recorded, and a published translation.",
        "cta": "Open in Telegram",
        "cta_note": "@CheckHadithBot · free · no sign-up · launching soon",
        "badge": "Beta",
        "beta": "Beta: this is an early version. Results can be wrong or incomplete. It is a search tool, not a fatwa: please check anything important with a qualified scholar.",
        "how_h": "How it works",
        "how1_h": "Send or forward",
        "how1": "A message, a forwarded post, or a screenshot. In groups, reply to the message with /check.",
        "how2_h": "We search",
        "how2": "Three ways at once: by meaning, by rare words and by spelling, across trusted collections in Arabic with Turkish and English translations.",
        "how3_h": "You get a clear answer",
        "how3": "Found: one clear match. Closest: possible matches for you to compare. Not found: not in the collections we search.",
        "how4_h": "Share it politely",
        "how4": "One tap gives a short, sourced message you can forward to the group the hadith came from.",
        "ex_h": "What a reply looks like",
        "ex_note": "A real entry, shown exactly as the bot shows it. Here the graders disagree, so every grading is listed with its grader.",
        "ex_status": "✅ Found: this text matches a hadith in our collections.",
        "ex_title": "Sunan Abi Dawud · No. 2",
        "ex_grades": "Gradings as recorded in the source (hadith-api):",
        "ex_tr_label": "Published translation (translator not stated in the source)",
        "ex_credit": "Data: hadith-api (fawazahmed0), edition {edition}, public domain",
        "ex_fatwa": "ℹ️ This is a search result, not a fatwa.",
        "pr_h": "Principles",
        "pr1_h": "Retrieve, never generate",
        "pr1": "No AI writes any part of an answer. The bot only finds texts that already exist in the sources.",
        "pr2_h": "Exactly as recorded",
        "pr2": "Hadith texts, gradings and translations are shown verbatim, with the grader's name and the source. Gradings are never merged into one verdict.",
        "pr3_h": "Honest when nothing is found",
        "pr3": '"Not found in the collections we search" does not mean the hadith is fabricated. Please ask a qualified scholar.',
        "pr4_h": "A search result, not a fatwa",
        "pr4": "Every reply says so. Questions that need a scholar are listed openly for review.",
        "src_h": "Sources and credits",
        "src1": "hadith-api by fawazahmed0 (public domain): the six books, Muwatta Malik and three forty-hadith collections, in Arabic with Turkish and English translations.",
        "src2": "HadeethEnc.com, the Encyclopedia of Translated Prophetic Hadiths: Arabic v1.8.0, Turkish v1.71.0, English v1.25.0. Shown without modification.",
        "src3": "Search model BAAI/bge-m3 (MIT) and Tesseract OCR (Apache-2.0). Neither writes text: they only help find it.",
        "src_more": "All versions and terms",
        "pv_h": "Privacy",
        "pv": "By default we store nothing: not your messages, not your images, not your user ID. Logs hold only event types, timings, a salted hash of your user ID and the match status.",
        "pv_more": "Privacy policy",
        "os_h": "Open source",
        "os": "The code, the data pipeline and the evaluation reports are public under the Apache-2.0 license. Native speakers and scholars can help review translations and open questions.",
        "os_code": "Code on GitHub",
        "os_eval": "Evaluation reports",
        "os_contrib": "How to help",
        "foot": "This is a search result, not a fatwa. Not being found in our collections does not mean a hadith is fabricated.",
    },
    "tr": {
        "title": "Hadis Kontrol: İletilen hadisleri güvenilir kaynaklarda kontrol edin",
        "name": "Hadis Kontrol",
        "tagline": "İletilen bir mesajda hadis mi var? Paylaşmadan önce kontrol edin.",
        "lead": "Hadis Kontrol ücretsiz bir Telegram botudur. Arapça, Türkçe veya İngilizce bir hadisi metin ya da ekran görüntüsü olarak gönderin veya iletin. Güvenilir kaynaklarda arar; kaynağı, âlimlerin hükümlerini kayıtlı olduğu şekliyle ve yayımlanmış bir tercümeyi gösterir.",
        "cta": "Telegram'da aç",
        "cta_note": "@CheckHadithBot · ücretsiz · kayıt gerekmez · yakında yayında",
        "badge": "Beta",
        "beta": "Beta: Bu erken bir sürümdür. Sonuçlar hatalı veya eksik olabilir. Bu bir arama aracıdır, fetva değildir: önemli konularda lütfen yetkin bir âlime danışın.",
        "how_h": "Nasıl çalışır",
        "how1_h": "Gönderin veya iletin",
        "how1": "Bir mesaj, iletilmiş bir gönderi veya ekran görüntüsü. Gruplarda mesajı /check ile yanıtlayın.",
        "how2_h": "Ararız",
        "how2": "Aynı anda üç yolla: anlama, nadir kelimelere ve yazılışa göre; Arapça kaynaklarda, Türkçe ve İngilizce tercümeleriyle.",
        "how3_h": "Açık bir cevap alırsınız",
        "how3": "Bulundu: tek ve açık bir eşleşme. En yakın: karşılaştırmanız için olası eşleşmeler. Bulunamadı: taradığımız kaynaklarda yok.",
        "how4_h": "Nazikçe paylaşın",
        "how4": "Tek dokunuşla, hadisin geldiği gruba iletebileceğiniz kısa ve kaynaklı bir mesaj alırsınız.",
        "ex_h": "Bir cevap nasıl görünür",
        "ex_note": "Gerçek bir kayıt, bot nasıl gösteriyorsa öyle. Burada hüküm verenler farklı düşünüyor; bu yüzden her hüküm, sahibinin adıyla listelenir.",
        "ex_status": "✅ Bulundu: Bu metin kaynaklarımızdaki bir hadisle eşleşiyor.",
        "ex_title": "Sünen-i Ebû Dâvûd · Hadis no. 2",
        "ex_grades": "Kaynakta kayıtlı hükümler (hadith-api):",
        "ex_tr_label": "Yayımlanmış tercüme (mütercim kaynakta belirtilmemiş)",
        "ex_credit": "Veri: hadith-api (fawazahmed0), {edition} baskısı, kamu malı",
        "ex_fatwa": "ℹ️ Bu bir arama sonucudur, fetva değildir.",
        "pr_h": "İlkeler",
        "pr1_h": "Bulur, asla üretmez",
        "pr1": "Cevapların hiçbir kısmını yapay zekâ yazmaz. Bot yalnızca kaynaklarda zaten bulunan metinleri bulur.",
        "pr2_h": "Kayıtlı olduğu gibi",
        "pr2": "Hadis metinleri, hükümler ve tercümeler, hüküm verenin adı ve kaynakla birlikte aynen gösterilir. Hükümler asla tek bir sonuçta birleştirilmez.",
        "pr3_h": "Bulamayınca dürüstçe söyler",
        "pr3": '"Taradığımız kaynaklarda bulunamadı" demek, hadisin uydurma olduğu anlamına gelmez. Lütfen ehil bir âlime danışın.',
        "pr4_h": "Arama sonucu, fetva değil",
        "pr4": "Her cevap bunu belirtir. Bir âlimin karar vermesi gereken sorular incelemeye açık şekilde listelenir.",
        "src_h": "Kaynaklar ve teşekkür",
        "src1": "fawazahmed0'ın hadith-api projesi (kamu malı): Kütüb-i Sitte, Muvatta ve üç kırk hadis derlemesi; Arapça metinler, Türkçe ve İngilizce tercümeleriyle.",
        "src2": "HadeethEnc.com, Tercümeli Hadis Ansiklopedisi: Arapça v1.8.0, Türkçe v1.71.0, İngilizce v1.25.0. Değiştirilmeden gösterilir.",
        "src3": "Arama modeli BAAI/bge-m3 (MIT) ve Tesseract OCR (Apache-2.0). İkisi de metin yazmaz; yalnızca bulmaya yardım eder.",
        "src_more": "Tüm sürümler ve koşullar",
        "pv_h": "Gizlilik",
        "pv": "Varsayılan olarak hiçbir şey saklamayız: mesajlarınızı, resimlerinizi ve kullanıcı kimliğinizi saklamayız. Kayıtlarda yalnızca olay türleri, süreler, kullanıcı kimliğinizin tuzlanmış bir özeti ve eşleşme durumu bulunur.",
        "pv_more": "Gizlilik politikası",
        "os_h": "Açık kaynak",
        "os": "Kod, veri hattı ve değerlendirme raporları Apache-2.0 lisansıyla herkese açıktır. Anadili Türkçe veya Arapça olanlar ve âlimler, tercümeleri ve açık soruları incelemeye yardım edebilir.",
        "os_code": "GitHub'daki kod",
        "os_eval": "Değerlendirme raporları",
        "os_contrib": "Nasıl yardım edebilirsiniz",
        "foot": "Bu bir arama sonucudur, fetva değildir. Kaynaklarımızda bulunamaması, bir hadisin uydurma olduğu anlamına gelmez.",
    },
    "ar": {
        "title": "تحقّق من الحديث: تحقّق من الأحاديث المتداولة في مجموعات موثوقة",
        "name": "تحقّق من الحديث",
        "tagline": "وصلك حديث في رسالة متداولة؟ تحقّق منه قبل أن تنشره.",
        "lead": "«تحقّق من الحديث» بوت مجاني على تيليجرام. أرسل حديثًا أو أعِد توجيهه، نصًّا أو لقطة شاشة، بالعربية أو التركية أو الإنجليزية. يبحث في مجموعات موثوقة ويعرض المصدر، وأحكام العلماء كما وردت في المصدر، وترجمة منشورة.",
        "cta": "افتح في تيليجرام",
        "cta_note": "‎@CheckHadithBot · مجاني · بلا تسجيل · قريبًا",
        "badge": "تجريبي",
        "beta": "نسخة تجريبية: هذا إصدار مبكر، وقد تكون النتائج خاطئة أو ناقصة. هذه أداة بحث وليست فتوى؛ فارجع إلى عالم مختص في كل أمر مهم.",
        "how_h": "كيف يعمل",
        "how1_h": "أرسل أو أعِد التوجيه",
        "how1": "رسالة، أو منشور معاد توجيهه، أو لقطة شاشة. في المجموعات: ردّ على الرسالة بالأمر /check.",
        "how2_h": "نبحث",
        "how2": "بثلاث طرق معًا: بالمعنى، وبالكلمات النادرة، وبالرسم الإملائي، في مجموعات موثوقة بالعربية مع ترجمات تركية وإنجليزية.",
        "how3_h": "تحصل على جواب واضح",
        "how3": "وُجد: تطابق واحد واضح. الأقرب: نتائج محتملة لتقارنها بنفسك. لم يوجد: ليس في المجموعات التي نبحث فيها.",
        "how4_h": "شارك بلطف",
        "how4": "بلمسة واحدة تحصل على رسالة قصيرة موثّقة بالمصدر، تعيد توجيهها إلى المجموعة التي جاء منها الحديث.",
        "ex_h": "كيف يبدو الرد",
        "ex_note": "مدخل حقيقي كما يعرضه البوت تمامًا. هنا اختلف المحكِّمون، فيُعرض كل حكم مع اسم صاحبه.",
        "ex_status": "✅ وُجد: هذا النص يطابق حديثًا في مجموعاتنا.",
        "ex_title": "سنن أبي داود · رقم 2",
        "ex_grades": "الأحكام كما وردت في المصدر (hadith-api):",
        "ex_tr_label": "",
        "ex_credit": "البيانات: hadith-api (fawazahmed0)، النسخة {edition}، ملكية عامة",
        "ex_fatwa": "ℹ️ هذه نتيجة بحث، وليست فتوى.",
        "pr_h": "المبادئ",
        "pr1_h": "يسترجع ولا يولّد",
        "pr1": "لا يكتب الذكاء الاصطناعي أي جزء من الإجابة. البوت يجد فقط نصوصًا موجودة أصلًا في المصادر.",
        "pr2_h": "كما ورد تمامًا",
        "pr2": "تُعرض نصوص الأحاديث والأحكام والترجمات كما وردت، مع اسم صاحب الحكم والمصدر. ولا تُدمج الأحكام أبدًا في حكم واحد.",
        "pr3_h": "صادق حين لا يجد",
        "pr3": "«لم يُعثر عليه في المجموعات التي نبحث فيها» لا يعني أن الحديث موضوع. يُرجى سؤال عالم مختص.",
        "pr4_h": "نتيجة بحث، وليست فتوى",
        "pr4": "كل رد ينص على ذلك. والمسائل التي تحتاج إلى قرار عالم مدرجة علنًا للمراجعة.",
        "src_h": "المصادر والشكر",
        "src1": "مشروع hadith-api لـ fawazahmed0 (ملكية عامة): الكتب الستة وموطأ مالك وثلاث مجموعات من الأربعين، بالعربية مع ترجمات تركية وإنجليزية.",
        "src2": "موقع HadeethEnc.com، موسوعة الأحاديث النبوية المترجمة: العربية v1.8.0، التركية v1.71.0، الإنجليزية v1.25.0. تُعرض دون أي تعديل.",
        "src3": "نموذج البحث BAAI/bge-m3 (MIT) وبرنامج Tesseract للتعرّف على النصوص في الصور (Apache-2.0). لا يكتب أيٌّ منهما نصًّا، بل يساعدان على إيجاده فقط.",
        "src_more": "كل الإصدارات والشروط",
        "pv_h": "الخصوصية",
        "pv": "لا نحفظ أي شيء افتراضيًا: لا رسائلك ولا صورك ولا معرّف حسابك. تحتوي السجلات فقط على أنواع الأحداث والأوقات وبصمة مُملَّحة لمعرّفك وحالة المطابقة.",
        "pv_more": "سياسة الخصوصية",
        "os_h": "مفتوح المصدر",
        "os": "الشيفرة وخط معالجة البيانات وتقارير التقييم كلها متاحة للعموم بترخيص Apache-2.0. ويمكن للناطقين بالعربية والتركية وللعلماء المساعدة في مراجعة الترجمات والمسائل المفتوحة.",
        "os_code": "الشيفرة على GitHub",
        "os_eval": "تقارير التقييم",
        "os_contrib": "كيف تساعد",
        "foot": "هذه نتيجة بحث، وليست فتوى. وعدم العثور على حديث في مجموعاتنا لا يعني أنه موضوع.",
    },
}


def _example() -> dict[str, object]:
    def hadith(edition: str) -> dict[str, object]:
        data = json.loads((FIXTURE / f"{edition}.json").read_text("utf-8"))
        return next(h for h in data["hadiths"] if h["hadithnumber"] == 2)

    ar = hadith("ara-abudawud")
    return {
        "ar": ar["text"],
        "tr": hadith("tur-abudawud")["text"],
        "en": hadith("eng-abudawud")["text"],
        "grades": ar["grades"],
    }


def _e(s: str) -> str:
    return html.escape(s, quote=False)


def page(lang: str) -> str:
    t = T[lang]
    ex = _example()
    rtl = lang == "ar"
    other = " · ".join(
        f'<a href="../{code}/" hreflang="{code}" lang="{code}">{name}</a>'
        if code != lang
        else f'<span aria-current="page" lang="{code}">{name}</span>'
        for code, name in LANG_NAMES.items()
    )
    alternates = "\n".join(
        f'  <link rel="alternate" hreflang="{c}" href="../{c}/">' for c in LANG_NAMES
    )
    grades = "\n".join(
        f"          <li>{_e(g['name'])}: {_e(g['grade'])}</li>"  # type: ignore[index]
        for g in ex["grades"]  # type: ignore[attr-defined]
    )
    translation = ""
    if lang != "ar":
        edition = "tur-abudawud" if lang == "tr" else "eng-abudawud"
        translation = f"""
        <p class="label">{_e(t["ex_tr_label"])}</p>
        <p class="tr-text" lang="{lang}">{_e(str(ex[lang]))}</p>
        <p class="credit">{_e(t["ex_credit"].format(edition=edition))}</p>"""
    steps = "\n".join(
        f"""      <li><h3>{_e(t[f"how{n}_h"])}</h3><p>{_e(t[f"how{n}"])}</p></li>"""
        for n in range(1, 5)
    )
    principles = "\n".join(
        f"""      <li><h3>{_e(t[f"pr{n}_h"])}</h3><p>{_e(t[f"pr{n}"])}</p></li>"""
        for n in range(1, 5)
    )
    return f"""<!DOCTYPE html>
<html lang="{lang}" dir="{"rtl" if rtl else "ltr"}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_e(t["title"])}</title>
  <meta name="description" content="{html.escape(t["tagline"])}">
{alternates}
  <link rel="stylesheet" href="../style.css">
</head>
<body>
  <a class="skip" href="#main">{_e(t["name"])}</a>
  <header class="top">
    <span class="brand">{_e(t["name"])} <span class="badge">{_e(t["badge"])}</span></span>
    <nav aria-label="Language">{other}</nav>
  </header>
  <main id="main">
    <p class="beta" role="note">{_e(t["beta"])}</p>
    <section class="hero">
      <h1>{_e(t["tagline"])}</h1>
      <p class="lead">{_e(t["lead"])}</p>
      <p><a class="button" href="{BOT_URL}">{_e(t["cta"])}</a></p>
      <p class="note">{_e(t["cta_note"])}</p>
    </section>

    <section>
      <h2>{_e(t["how_h"])}</h2>
      <ol class="steps">
{steps}
      </ol>
    </section>

    <section>
      <h2>{_e(t["ex_h"])}</h2>
      <p>{_e(t["ex_note"])}</p>
      <figure class="reply">
        <p class="status">{_e(t["ex_status"])}</p>
        <p class="title">{_e(t["ex_title"])}</p>
        <p class="ar-text" lang="ar" dir="rtl">{_e(str(ex["ar"]))}</p>
        <p class="credit">{_e(t["ex_credit"].format(edition="ara-abudawud"))}</p>
        <p class="label">{_e(t["ex_grades"])}</p>
        <ul class="grades" lang="en" dir="ltr">
{grades}
        </ul>{translation}
        <p class="fatwa">{_e(t["ex_fatwa"])}</p>
      </figure>
    </section>

    <section>
      <h2>{_e(t["pr_h"])}</h2>
      <ul class="cards">
{principles}
      </ul>
    </section>

    <section>
      <h2>{_e(t["src_h"])}</h2>
      <ul>
        <li>{_e(t["src1"])}</li>
        <li>{_e(t["src2"])}</li>
        <li>{_e(t["src3"])}</li>
      </ul>
      <p><a href="{REPO}/blob/main/docs/DATA_SOURCES.md">{_e(t["src_more"])}</a></p>
    </section>

    <section>
      <h2>{_e(t["pv_h"])}</h2>
      <p>{_e(t["pv"])}</p>
      <p><a href="{REPO}/blob/main/PRIVACY.md">{_e(t["pv_more"])}</a></p>
    </section>

    <section>
      <h2>{_e(t["os_h"])}</h2>
      <p>{_e(t["os"])}</p>
      <p class="links">
        <a href="{REPO}">{_e(t["os_code"])}</a> ·
        <a href="{REPO}/tree/main/eval/reports">{_e(t["os_eval"])}</a> ·
        <a href="{REPO}/blob/main/CONTRIBUTING.md">{_e(t["os_contrib"])}</a>
      </p>
    </section>
  </main>
  <footer>
    <p>{_e(t["foot"])}</p>
    <p class="small">Apache-2.0 · <a href="{REPO}">github.com/Awsan01/hadith-check</a></p>
  </footer>
</body>
</html>
"""


ROOT_INDEX = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Hadith Check · تحقّق من الحديث · Hadis Kontrol</title>
  <link rel="stylesheet" href="style.css">
  <script>
    // Send visitors to their language; the links below work without JavaScript.
    (function () {
      var langs = (navigator.languages || [navigator.language || "en"]).map(function (l) {
        return l.toLowerCase().slice(0, 2);
      });
      for (var i = 0; i < langs.length; i++) {
        if (["ar", "tr", "en"].indexOf(langs[i]) !== -1) {
          location.replace(langs[i] + "/");
          return;
        }
      }
      location.replace("en/");
    })();
  </script>
</head>
<body>
  <main class="chooser">
    <h1>Hadith Check · <span lang="ar">تحقّق من الحديث</span> · <span lang="tr">Hadis Kontrol</span></h1>
    <p>
      <a href="ar/" lang="ar" hreflang="ar">العربية</a> ·
      <a href="tr/" lang="tr" hreflang="tr">Türkçe</a> ·
      <a href="en/" lang="en" hreflang="en">English</a>
    </p>
  </main>
</body>
</html>
"""


def render_all() -> dict[str, str]:
    out = {"index.html": ROOT_INDEX}
    for lang in T:
        out[f"{lang}/index.html"] = page(lang)
    return out


def main() -> None:
    for rel, content in render_all().items():
        path = SITE / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
