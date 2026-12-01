from zh_coach.parse import ParseError, cjk_ratio, extract_json


def test_plain_json():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_fenced_json():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_prose_wrapped_json():
    text = 'Sure, here you go:\n{"a": {"b": [1, 2]}}\nHope that helps!'
    assert extract_json(text) == {"a": {"b": [1, 2]}}


def test_trailing_comma():
    assert extract_json('{"a": 1, "b": [1, 2,],}') == {"a": 1, "b": [1, 2]}


def test_brace_in_string_is_ignored():
    assert extract_json('{"a": "use {braces}", "b": 2}') == {"a": "use {braces}", "b": 2}


def test_empty_raises():
    try:
        extract_json("   ")
    except ParseError as exc:
        assert "empty" in str(exc)
    else:
        raise AssertionError("expected ParseError")


def test_garbage_raises_with_excerpt():
    try:
        extract_json("no json here at all")
    except ParseError as exc:
        assert exc.excerpt == "no json here at all"
    else:
        raise AssertionError("expected ParseError")


def test_cjk_ratio():
    assert cjk_ratio("我要两斤") == 1.0
    assert cjk_ratio("I want two jin") == 0.0
    assert 0.2 < cjk_ratio("我要 two 斤") < 0.8
    assert cjk_ratio("   ") == 0.0
