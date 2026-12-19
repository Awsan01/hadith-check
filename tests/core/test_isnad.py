from hadith_check.core.isnad import SplitMethod, split_isnad_matn

BUKHARI_1 = (
    "حَدَّثَنَا الْحُمَيْدِيُّ عَبْدُ اللَّهِ بْنُ الزُّبَيْرِ ، قَالَ : حَدَّثَنَا سُفْيَانُ ، "
    "قَالَ : سَمِعْتُ رَسُولَ اللَّهِ صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ، يَقُولُ : "
    '" إِنَّمَا الْأَعْمَالُ بِالنِّيَّاتِ، وَإِنَّمَا لِكُلِّ امْرِئٍ مَا نَوَى'
)


def test_prophet_marker_with_speech_after() -> None:
    r = split_isnad_matn(BUKHARI_1)
    assert r.method is SplitMethod.PROPHET_MARKER
    assert r.matn.startswith('" إِنَّمَا الْأَعْمَالُ')
    assert r.isnad.startswith("حَدَّثَنَا الْحُمَيْدِيُّ")


def test_speech_verb_before_prophet() -> None:
    text = 'عَنْ أَبِي هُرَيْرَةَ، قَالَ: قَالَ رَسُولُ اللَّهِ ـ صلى الله عليه وسلم ـ "مَنْ صَامَ رَمَضَانَ إِيمَانًا وَاحْتِسَابًا"'
    r = split_isnad_matn(text)
    assert r.matn == '"مَنْ صَامَ رَمَضَانَ إِيمَانًا وَاحْتِسَابًا"'


def test_prophet_in_narrative_keeps_clause() -> None:
    text = (
        "حَدَّثَنَا سُفْيَانُ، عَنِ الأَسْوَدِ، قَالَ سَمِعْتُ جُنْدَبًا، يَقُولُ "
        "اشْتَكَى النَّبِيُّ صلى الله عليه وسلم فَلَمْ يَقُمْ لَيْلَةً أَوْ لَيْلَتَيْنِ"
    )
    r = split_isnad_matn(text)
    assert r.matn.startswith("اشْتَكَى النَّبِيُّ")


def test_compiler_commentary_is_cut() -> None:
    text = (
        "عَنِ ابْنِ عَبَّاسٍ، قَالَ كُنَّا مَعَ رَسُولِ اللَّهِ صلى الله عليه وسلم "
        "فِي سَفَرٍ فَحَضَرَ الأَضْحَى ‏.‏ قَالَ أَبُو عِيسَى وَفِي الْبَابِ عَنْ أَبِي الأَسْوَدِ"
    )
    r = split_isnad_matn(text)
    assert "أَبُو عِيسَى" not in r.matn
    assert r.matn.endswith("الأَضْحَى")


def test_qala_fallback() -> None:
    text = "حَدَّثَنَا سَعِيدٌ، عَنْ قَتَادَةَ، نَحْوَهُ قَالَ : فَكَفِّرْ عَنْ يَمِينِكَ ثُمَّ ائْتِ"
    r = split_isnad_matn(text)
    assert r.method is SplitMethod.QALA_MARKER
    assert r.matn.startswith("فَكَفِّرْ")


def test_english_narrated_prefix() -> None:
    r = split_isnad_matn("Narrated Jabir ibn Abdullah: When the Prophet (ﷺ) felt the need")
    assert r.method is SplitMethod.NARRATED_PREFIX
    assert r.matn == "When the Prophet (ﷺ) felt the need"
    assert r.isnad == "Narrated Jabir ibn Abdullah:"


def test_no_marker_returns_whole_text() -> None:
    text = "وَحَدَّثَنِي عَنْ مَالِكٍ، أَنَّهُ بَلَغَهُ أَنَّ الْهِلاَلَ رُئِيَ"
    r = split_isnad_matn(text)
    assert r.method is SplitMethod.NONE
    assert r.matn == text
    assert r.isnad == ""


def test_parts_are_verbatim_slices() -> None:
    r = split_isnad_matn(BUKHARI_1)
    assert r.matn in BUKHARI_1
    assert r.isnad in BUKHARI_1
