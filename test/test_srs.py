from zh_coach import srs

NOW = 1_700_000_000


def test_new_card_is_due_immediately():
    card = srs.new_card("多少钱一斤？", "duōshao qián yì jīn?", "How much per jin?", now=NOW)
    assert card["due"] == NOW
    assert card["interval"] == 0
    assert card["reps"] == 0


def test_successful_reviews_grow_interval():
    card = srs.new_card("你好", "nǐ hǎo", "hello", now=NOW)
    card = srs.grade(card, 5, now=NOW)
    assert card["interval"] == 1 and card["reps"] == 1
    card = srs.grade(card, 5, now=NOW + 86400)
    assert card["interval"] == 3 and card["reps"] == 2
    card = srs.grade(card, 5, now=NOW + 2 * 86400)
    assert card["interval"] > 3
    assert card["due"] > NOW + 2 * 86400


def test_failure_resets_reps_and_lowers_ease():
    card = srs.new_card("你好", "nǐ hǎo", "hello", now=NOW)
    card = srs.grade(card, 5, now=NOW)
    card = srs.grade(card, 1, now=NOW + 86400)
    assert card["reps"] == 0
    assert card["interval"] == 0
    assert card["lapses"] == 1
    assert card["ease"] < 2.3


def test_ease_is_clamped():
    card = srs.new_card("x", "x", "x", now=NOW)
    for _ in range(20):
        card = srs.grade(card, 0, now=NOW)
    assert card["ease"] == srs.MIN_EASE


def test_due_cards_sorted():
    a = srs.new_card("a", "a", "a", now=NOW)
    b = srs.new_card("b", "b", "b", now=NOW)
    a["due"] = NOW - 100
    b["due"] = NOW - 50
    cards = {"a": a, "b": b}
    assert [c["zh"] for c in srs.due_cards(cards, now=NOW)] == ["a", "b"]


def test_quality_from_score():
    assert srs.quality_from_score(0) == 0
    assert srs.quality_from_score(0.5) == 3
    assert srs.quality_from_score(1) == 5
    assert srs.quality_from_score(2) == 5
