import json

from harborlog.render import render_json, render_text


def test_render_dict_sorted_with_nested() -> None:
    text = render_text({"b": 2, "a": {"x": 1}, "c": None})
    assert text == "a:\n  x: 1\nb: 2\nc: -"


def test_render_list_of_rows() -> None:
    text = render_text([{"id": 1, "code": "A1"}, {"id": 2, "code": "A2"}])
    assert text == "code=A1  id=1\ncode=A2  id=2"
    assert render_text([]) == "(none)"


def test_render_json_round_trip() -> None:
    assert json.loads(render_json({"a": [1, 2]})) == {"a": [1, 2]}
