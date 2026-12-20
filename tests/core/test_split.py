from hadith_check.core.split import find_split

A = [
    "انما",
    "الاعمال",
    "بالنيات",
    "وانما",
    "لكل",
    "امري",
    "ما",
    "نوي",
    "فمن",
    "كانت",
    "هجرته",
    "الي",
    "دنيا",
    "يصيبها",
]
B = [
    "من",
    "صام",
    "رمضان",
    "ايمانا",
    "واحتسابا",
    "غفر",
    "له",
    "ما",
    "تقدم",
    "من",
    "ذنبه",
    "والصلاه",
    "خير",
]


def test_splits_two_pasted_hadiths() -> None:
    s = find_split(A + B, set(A))
    assert s is not None
    assert s.matched == A
    assert s.rest == B
    assert not s.rest_first


def test_rest_can_come_first() -> None:
    s = find_split(B + A, set(A))
    assert s is not None
    assert s.rest == B
    assert s.rest_first


def test_no_split_for_a_single_hadith_or_noise() -> None:
    assert find_split(A, set(A)) is None  # fully covered
    assert find_split(B, set(A)) is None  # nothing matched well
    assert find_split(A[:5] + B[:5], set(A)) is None  # too short to split


def test_shared_common_words_do_not_prevent_the_split() -> None:
    # "من" and "له" appear in both texts; the split still lands at the junction (a shared
    # word right at the boundary may join the matched side, which does not hurt search).
    s = find_split(A + B, set(A) | {"من", "له"})
    assert s is not None
    assert abs(s.cut - len(A)) <= 1
