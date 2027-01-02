"""How cards are taken apart. These need no sync server."""

from __future__ import annotations

from pathlib import Path

import pytest
from anki import lang
from anki.collection import Collection

from anki_sync_hub import study
from anki_sync_hub.study_cards import card_face, card_words

MEDIA = "/api/study/accounts/1/media/"
OLD_STYLE = """.card {
 font-family: arial;
 font-size: 20px;
 text-align: center;
 color: black;
 background-color: white;
}
"""


@pytest.fixture
def collection(tmp_path: Path):
    collection = Collection(str(tmp_path / "collection.anki2"))
    yield collection
    collection.close()


def _faces(collection: Collection, notetype: str, *fields: str) -> list[dict]:
    note = collection.new_note(collection.models.by_name(notetype))
    note.fields[: len(fields)] = fields
    collection.add_note(note, 1)
    return [card_face(card, MEDIA) for card in note.cards()]


def _basic(collection: Collection, front: str, back: str = "back") -> dict:
    [face] = _faces(collection, "Basic", front, back)
    return face


def test_a_basic_card_looks_like_the_prototype(collection: Collection) -> None:
    face = _basic(collection, "記憶", "memory<div>きおく · kioku</div><div>記憶に残る。</div>")
    assert face == {
        "kind": "plain",
        "lang": "ja",
        "size": "sign",
        "front": {"html": "記憶", "audio": []},
        "back": {"html": "memory", "details": ["きおく · kioku", "記憶に残る。"], "audio": []},
        "autoplay": True,
    }


def test_a_reversed_card_is_plain_in_both_directions(collection: Collection) -> None:
    faces = _faces(collection, "Basic (and reversed card)", "front", "back")
    assert [(face["kind"], face["front"]["html"], face["back"]["html"]) for face in faces] == [
        ("plain", "front", "back"),
        ("plain", "back", "front"),
    ]


def test_a_cloze_card_reveals_its_words_in_place(collection: Collection) -> None:
    [first, second] = _faces(
        collection, "Cloze", "The {{c1::quick::speed}} {{c2::fox}}", "extra<br>more"
    )
    assert first["kind"] == second["kind"] == "cloze"
    assert first["front"]["html"] == 'The <span class="cloze">[speed]</span> <span>fox</span>'
    assert first["back"]["html"] == 'The <span class="cloze">quick</span> <span>fox</span>'
    assert first["back"]["details"] == ["extra", "more"]
    # Anki puts the hidden words in an attribute of the question.
    assert "quick" not in str(first["front"])
    assert second["front"]["html"] == 'The <span>quick</span> <span class="cloze">[...]</span>'
    [alone] = _faces(collection, "Cloze", "{{c1::one<br>two}}")
    assert alone["back"] == {
        "html": '<span class="cloze">one</span><br><span class="cloze">two</span>',
        "details": [],
        "audio": [],
    }


def test_a_french_collection_works(tmp_path: Path) -> None:
    lang.set_lang("fr")
    try:
        collection = Collection(str(tmp_path / "collection.anki2"))
    finally:
        lang.set_lang("en")
    try:
        assert collection.models.by_name("Basic") is None
        [face] = _faces(collection, "Basique", "chien", "dog")
        assert (face["kind"], face["back"]["html"]) == ("plain", "dog")
        [face] = _faces(collection, "Texte à trous", "le {{c1::chien}}")
        assert face["kind"] == "cloze"
    finally:
        collection.close()


@pytest.mark.parametrize(
    "side",
    [
        "<script>alert(1)</script>",
        '<a href="javascript:alert(1)">x</a>',
        '<span style="color: red">x</span>',
        '<font color="red">x</font>',
        "<table><tr><td>x</td></tr></table>",
        "<hr>",
        '<img src="https://example.com/x.png">',
        '<img src="//example.com/x.png">',
        '<img src="data:image/png;base64,AAAA">',
        "\\(x^2\\)",
        "\\[x^2\\]",
        "<style>.card { display: none }</style>",
        "<svg onload=alert(1)>",
        "<math>x</math>",
    ],
)
def test_anything_unusual_is_framed(collection: Collection, side: str) -> None:
    for face in (_basic(collection, side), _basic(collection, "front", side)):
        assert face["kind"] == "frame"
        assert face["cardClass"] == "card card1"


def test_plain_cards_keep_no_attributes(collection: Collection) -> None:
    face = _basic(
        collection,
        '<b onclick="x()" style="color: red" id="a">one</b><img src="a b#1.png" onerror="x()" '
        'style="width: 1px"><div class="x">two &lt;script&gt; &amp;amp;</div>',
    )
    assert face["front"]["html"] == (
        f'<b>one</b><img src="{MEDIA}a%20b%231.png" alt=""><br>two &lt;script&gt; &amp;amp;'
    )


def test_formatting_goes_on_over_lines_and_is_always_closed(collection: Collection) -> None:
    face = _basic(
        collection, "x", "<b>one<br>two</b><br></i>three<ul><li>a<br>b<li>c</ul>four<u>five"
    )
    back = face["back"]
    assert [back["html"], *back["details"]] == [
        "<b>one</b>",
        "<b>two</b>",
        "three",
        "<ul><li>a<br>b</li><li>c</li></ul>",
        "four<u>five</u>",
    ]


def test_changed_note_types_are_framed(collection: Collection) -> None:
    model = collection.models.by_name("Basic")
    default = model["css"]
    for style, kind in (
        (default + ".card { color: red }", "frame"),
        ("", "frame"),
        (default.replace("    ", "\t"), "plain"),
        # Anki before 2.1.55, and without a word about where the note type comes from.
        (OLD_STYLE, "plain"),
    ):
        model["css"] = style
        model["originalStockKind"] = 0
        collection.models.update_dict(model)
        assert _basic(collection, "front")["kind"] == kind, style
    template = model["tmpls"][0]
    # The reading above the line is not on the front, so it must not get lost.
    template["afmt"] = "{{Front}} (reading)<hr id=answer>{{Back}}"
    collection.models.update_dict(model)
    assert _basic(collection, "front")["kind"] == "frame"


def test_a_style_cannot_end_early(collection: Collection) -> None:
    model = collection.models.by_name("Basic")
    model["css"] = ".card { color: red } </style><img src=x>"
    collection.models.update_dict(model)
    assert "</" not in _basic(collection, "front")["css"]


def test_typed_answers_show_the_right_one(collection: Collection) -> None:
    [face] = _faces(collection, "Basic (type in the answer)", "2 + 2", "four &amp; <b>4</b>")
    assert face["kind"] == "frame"
    assert "[[type" not in str(face)
    assert face["front"]["html"].strip() == "2 + 2"
    assert face["back"]["html"].endswith("four &amp; <b>4</b>")

    model = collection.models.by_name("Cloze")
    model["tmpls"][0]["qfmt"] = "{{cloze:Text}}{{type:cloze:Text}}"
    model["tmpls"][0]["afmt"] = "<p>{{type:cloze:Text}}</p>"
    collection.models.update_dict(model)
    [face] = _faces(collection, "Cloze", "a {{c1::b}} c")
    assert face["back"]["html"] == "<p>b</p>"


def test_sounds_come_in_order_and_speech_is_left_out(collection: Collection) -> None:
    face = _basic(collection, "[sound:a b.mp3]one", "two[sound:ü.mp3]<br>[sound:c.mp3]")
    assert face["front"] == {"html": "one", "audio": [f"{MEDIA}a%20b.mp3"]}
    assert face["back"]["html"] == "two"
    assert face["back"]["details"] == []
    assert face["back"]["audio"] == [f"{MEDIA}%C3%BC.mp3", f"{MEDIA}c.mp3"]

    model = collection.models.by_name("Basic")
    model["css"] += ".card { color: red }"
    model["tmpls"][0]["qfmt"] = "{{tts en_US:Front}}{{Front}}"
    collection.models.update_dict(model)
    face = _basic(collection, "[sound:a.mp3]one", "two[sound:b.mp3]")
    assert face["front"]["audio"] == [None, f"{MEDIA}a.mp3"]
    assert 'data-audio="q:1"' in face["front"]["html"]
    assert 'data-audio="q:0"' not in face["front"]["html"]
    # The front's sounds stand in the back too.
    assert 'data-audio="q:1"' in face["back"]["html"]
    assert 'data-audio="a:0"' in face["back"]["html"]
    assert "anki:play" not in str(face)


def test_names_of_files_are_written_so_that_they_are_found(collection: Collection) -> None:
    model = collection.models.by_name("Basic")
    model["css"] += ".card { color: red }"
    collection.models.update_dict(model)
    assert (
        '<img src="a%20b%231.png">' in _basic(collection, '<img src="a b#1.png">')["front"]["html"]
    )


def test_languages_and_sizes_follow_the_text(collection: Collection) -> None:
    for front, back, language, size in (
        ("記憶", "memory", "zh", "sign"),
        ("記憶", "きおく", "ja", "sign"),
        ("记忆、", "memory", "zh", "sign"),
        ("カード", "card", "ja", "sign"),
        ("一二三四五六", "x", "zh", "words"),
        ("기억", "memory", None, "word"),
        ("HTML記", "x", None, "sign"),
        ("Canberra", "Capital", None, "word"),
        ("Relative minor of C major", "A minor", None, "words"),
        ("Brachial plexus", "x" * 61, None, "text"),
        ("x" * 61, "y", None, "text"),
        ("", "y", None, "word"),
    ):
        face = _basic(collection, front or '<img src="x.png">', back)
        assert (face.get("lang"), face["size"]) == (language, size), front


def test_a_hint_field_is_shown_with_the_front(collection: Collection) -> None:
    model = collection.models.by_name("Basic")
    collection.models.add_field(model, collection.models.new_field("Hint"))
    collection.models.update_dict(model)
    [face] = _faces(collection, "Basic", "front", "back", "a <b>hint</b>")
    assert face["hint"] == "a <b>hint</b>"
    assert "hint" not in _basic(collection, "front")
    model = collection.models.by_name("Basic")
    model["tmpls"][0]["qfmt"] += " {{Hint}}"
    collection.models.update_dict(model)
    [face] = _faces(collection, "Basic", "front", "back", "shown already")
    assert "hint" not in face


def test_the_engine_still_has_the_default_styles(collection: Collection) -> None:
    for kind in range(1, 7):
        assert ".card {" in study.stock_style(collection, kind)


def test_a_missing_media_folder_deletes_nothing_on_the_server(tmp_path: Path) -> None:
    session = study.StudySession(1, tmp_path / "collection.anki2")
    database = tmp_path / "collection.media.db2"
    session.open()
    session.close()
    database.write_bytes(b"what Anki knows about the files")
    session.open()
    session.close()
    assert database.exists()
    session.media_dir.rmdir()
    session.open()
    session.close()
    assert not database.exists() or database.read_bytes() != b"what Anki knows about the files"


@pytest.mark.parametrize(
    ("front", "back", "words"),
    [
        ("<b>one</b><br>two", "three<div>four</div>", ("one two", "three four")),
        ("a<script>alert(1)</script><style>b {}</style>", "[sound:x.mp3] &lt;b&gt;", ("a", "<b>")),
        ("x" * 500, "", ("x" * 159 + "…", "")),
        ('<img src="x.png">', "<table><tr><td>a</td><td>b</td></tr></table>", ("", "a b")),
    ],
)
def test_lists_show_a_card_in_plain_words(collection, front, back, words) -> None:
    note = collection.new_note(collection.models.by_name("Basic"))
    note["Front"], note["Back"] = front, back
    collection.add_note(note, 1)
    found = card_words(note.cards()[0])
    assert (found["front"], found["back"]) == words


def test_words_of_a_cloze_card_have_its_answer(collection: Collection) -> None:
    note = collection.new_note(collection.models.by_name("Cloze"))
    note["Text"] = "{{c1::記憶}}に残る"
    collection.add_note(note, 1)
    assert card_words(note.cards()[0]) == {
        "front": "[...]に残る",
        "back": "記憶に残る",
        "lang": "ja",
    }


def test_odd_html_in_a_field_that_is_not_on_the_card(collection: Collection) -> None:
    notetype = collection.models.by_name("Cloze")
    collection.models.add_field(notetype, collection.models.new_field("Source"))
    collection.models.update_dict(notetype)
    link = '<a href="https://example.com">Source</a>'
    [face] = _faces(collection, "Cloze", "The {{c1::answer}}", "extra", link)
    assert face["kind"] == "cloze"
    assert face["back"]["html"] == 'The <span class="cloze">answer</span><br>extra'


def test_tags_without_an_end_do_not_multiply(collection: Collection) -> None:
    front = "<b>" * 500 + "a<br>" * 500
    face = _basic(collection, front)
    assert (face["kind"], face["front"]["html"]) == ("frame", front)
    assert _basic(collection, "<b>" * 20 + "a<br>b")["kind"] == "plain"


@pytest.mark.parametrize(
    ("source", "shown"),
    [
        (" data:image/png;base64,AAAA", None),
        ("\thttps://example.com/x.png", None),
        ("java\nscript:x", None),
        (" a b.png\n", "/api/study/accounts/1/media/a%20b.png"),
    ],
)
def test_addresses_are_read_as_browsers_do(collection: Collection, source, shown) -> None:
    face = _basic(collection, f'<img src="{source}">')
    assert face["kind"] == ("plain" if shown else "frame")
    if shown:
        assert face["front"]["html"] == f'<img src="{shown}" alt="">'


@pytest.mark.parametrize(
    "side",
    [
        "<ul><li><div>one</div><div>two</div></li><li><p>three</p></li></ul>",
        ("<ul><li><b>one<li>two</ul>", "<ul><li><b>one</b></li><li>two</li></ul>"),
        (
            "<ul><li>one<ul><li>two</ul><li>three</ul>",
            "<ul><li>one<ul><li>two</li></ul></li><li>three</li></ul>",
        ),
        ("<ul><li><div>one</ul>two", "<ul><li><div>one</div></li></ul><br>two"),
    ],
)
def test_lists_keep_their_lines(collection: Collection, side) -> None:
    written, shown = (side, side) if isinstance(side, str) else side
    face = _basic(collection, written, "x")
    assert (face["kind"], face["front"]["html"]) == ("plain", shown)


def test_a_typed_answer_is_shown_without_its_sound(collection: Collection) -> None:
    [face] = _faces(collection, "Basic (type in the answer)", "listen", "hello [sound:a.mp3]")
    assert face["back"]["html"].endswith("<hr id=answer>\n\nhello")
