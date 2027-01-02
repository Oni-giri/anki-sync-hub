"""Fields as plain text, and back."""

from __future__ import annotations

import pytest

from anki_sync_hub.study_notes import field_to_text, text_to_field


@pytest.mark.parametrize(
    ("field", "text"),
    [
        ("", ""),
        ("one", "one"),
        ("one<br>two<br/>three", "one\ntwo\nthree"),
        ("one<div>two</div><div>three</div>", "one\ntwo\nthree"),
        ("<div>one</div>two", "one\ntwo"),
        ("one<div><br></div><div>two</div>", "one\n\ntwo"),
        ("one<br><div>two</div>", "one\ntwo"),
        ("one<br>", "one\n"),
        ("a &amp; b &lt;c&gt; &quot;d&quot;", 'a & b <c> "d"'),
        ("one\ntwo", "one two"),
        ("{{c1::記憶}} [sound:a.mp3] \\(x\\)", "{{c1::記憶}} [sound:a.mp3] \\(x\\)"),
    ],
)
def test_simple_fields_are_plain_text(field: str, text: str) -> None:
    assert field_to_text(field) == text
    # Saving it and reading it again changes nothing.
    assert field_to_text(text_to_field(text)) == text


@pytest.mark.parametrize(
    "field",
    [
        "<b>one</b>",
        '<div style="color: red">one</div>',
        '<br class="x">',
        "one</b>",
        '<img src="a.png">',
        "one<!-- two -->",
        "<!DOCTYPE html>",
        "<?php ?>",
        "<p>one</p>",
        "<style>a {}</style>",
    ],
)
def test_other_fields_keep_their_html(field: str) -> None:
    assert field_to_text(field) is None


def test_text_is_escaped() -> None:
    assert text_to_field('<b> & "x"\r\ny\rz') == '&lt;b&gt; &amp; "x"<br>y<br>z'
