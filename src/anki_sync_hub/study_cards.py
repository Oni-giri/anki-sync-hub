"""Turn a card into something the study app can show safely.

Cards come from shared decks, so their HTML can contain anything. A simple card is taken apart and
written again with a few harmless tags. Any other card goes to the browser as it is, for a frame
that runs no scripts.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import quote

from anki.cards import Card
from anki.collection import Collection
from anki.models import NotetypeDict
from anki.sound import AVTag, SoundOrVideoTag

from .study import stock_style

# `originalStockKind` of Anki's own note types.
STOCK_BASIC = 1
STOCK_CLOZE = 5

# Enough to know a card by in a list.
LIST_LENGTH = 160

_INLINE = frozenset({"b", "strong", "i", "em", "u", "sub", "sup", "ruby", "rt", "rp"})
_LISTS = frozenset({"ul", "ol", "li"})
_BLOCKS = frozenset({"div", "p"})
# Every line opens and closes them all again, so tags without an end would multiply.
_MOST_OPEN = 32
_PLAY = re.compile(r"\[anki:play:([qa]):(\d+)\]")
_TYPED = re.compile(r"\[\[type:(.+?)\]\]", re.DOTALL)
# The same sounds, as they are written in a field.
_PLAYABLE = re.compile(r"\[sound:[^\]]*\]|\[anki:tts[^\]]*\].*?\[/anki:tts\]", re.DOTALL)
_KANA = re.compile("[\u3041-\u30ff\uff66-\uff9f]")
_HAN = re.compile("[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]")
_LETTER = re.compile(r"[^\W\d_]")


class _Line:
    """One line of a side, as HTML and as the text in it."""

    def __init__(self, html_text: str, text: str):
        self.html = html_text
        self.text = text

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Line) and self.html == other.html


class _Unusual(Exception):
    """The side has something that only a frame can show."""


class _SideParser(HTMLParser):
    """Write a side again from a short list of tags. Nothing else gets through."""

    def __init__(self, media_url: str):
        super().__init__(convert_charrefs=True)
        self.media_url = media_url
        self.lines: list[_Line] = []
        # Where `<hr id=answer>` stood, counted in lines.
        self.answer_at: int | None = None
        self._html: list[str] = []
        self._text: list[str] = []
        self._shown = False
        self._open: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "br":
            if self._in_list():
                self._html.append("<br>")
            else:
                self._end_line()
        elif tag == "img":
            self._image(values.get("src") or "")
        elif tag == "hr" and values.get("id") == "answer" and self.answer_at is None:
            self._end_line()
            self.answer_at = len(self.lines)
        elif tag in _BLOCKS and not self._in_list():
            self._end_line()
        elif tag in _BLOCKS:
            self._start(tag, f"<{tag}>")
        elif tag in _LISTS:
            if not self._in_list():
                self._end_line()
            if tag == "li" and self._in_list() == "li":
                self.handle_endtag("li")
            self._start(tag, f"<{tag}>")
        elif tag in _INLINE:
            self._start(tag, f"<{tag}>")
        elif tag == "span" and values.get("class") == "cloze":
            self._start(tag, '<span class="cloze">')
        elif tag == "span" and values.get("class") == "cloze-inactive":
            self._start(tag, "<span>")
        else:
            raise _Unusual

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCKS and not self._in_list():
            self._end_line()
            return
        if all(name != tag for name, _start in self._open):
            return
        while self._open:
            name, _start = self._open.pop()
            self._html.append(f"</{name}>")
            if name == tag:
                break
        if tag in _LISTS and not self._in_list():
            self._end_line()

    def handle_data(self, data: str) -> None:
        text = _PLAY.sub("", data)
        self._html.append(html.escape(text))
        self._text.append(text)

    def finish(self) -> list[_Line]:
        self.close()
        self._end_line()
        return self.lines

    def _in_list(self) -> str | None:
        """The innermost open tag of a list."""
        return next((name for name, _start in reversed(self._open) if name in _LISTS), None)

    def _start(self, name: str, start: str) -> None:
        if len(self._open) == _MOST_OPEN:
            raise _Unusual
        self._open.append((name, start))
        self._html.append(start)

    def _image(self, source: str) -> None:
        # Browsers leave these out of an address.
        source = re.sub(r"[\t\r\n]", "", source).strip()
        if re.match(r"(?:[a-z][a-z0-9+.-]*:|//)", source, re.IGNORECASE):
            # Only a frame keeps such an image, and the page's policy decides there.
            raise _Unusual
        self._html.append(
            f'<img src="{html.escape(self.media_url + quote(source, safe=""))}" alt="">'
        )
        self._shown = True

    def _end_line(self) -> None:
        # Formatting goes on in the next line.
        closing = "".join(f"</{name}>" for name, _start in reversed(self._open))
        text = " ".join("".join(self._text).split())
        if text or self._shown:
            self.lines.append(_Line("".join(self._html).strip() + closing, text))
        self._html = [start for _name, start in self._open]
        self._text = []
        self._shown = False


def _parse(side: str, media_url: str) -> _SideParser:
    parser = _SideParser(media_url)
    parser.feed(side)
    parser.finish()
    return parser


def _same_style(style: str, other: str) -> bool:
    return "".join(style.split()) == "".join(other.split())


def _has_default_style(collection: Collection, notetype: NotetypeDict) -> bool:
    """Tell whether the note type looks as Anki made it, also if an older Anki did."""
    is_cloze = notetype["type"] == 1
    # Older note types don't say what they were made from.
    kind = notetype.get("originalStockKind") or (STOCK_CLOZE if is_cloze else STOCK_BASIC)
    default = stock_style(collection, kind)
    older = default.replace("line-height: 1.5;", "")
    return any(_same_style(notetype["css"], style) for style in (default, older))


def _audio(tags: list[AVTag], media_url: str) -> list[str | None]:
    """The addresses of a side's sounds. Text to speech has none."""
    return [
        media_url + quote(tag.filename, safe="") if isinstance(tag, SoundOrVideoTag) else None
        for tag in tags
    ]


def _language(front: str, everything: str) -> str | None:
    if _KANA.search(everything):
        return "ja"
    letters = _LETTER.findall(front)
    if letters and all(_HAN.match(letter) for letter in letters):
        return "zh"
    return None


def _size(front: str, back: str) -> str:
    """How large the text can be. These are the prototype's sizes."""
    eastern = bool(_HAN.search(front) or _KANA.search(front))
    if len(back) > 60 or len(front) > 60:
        return "text"
    if max(len(front) * (2.2 if eastern else 1), len(back) / 5) > 12:
        return "words"
    return "sign" if eastern and len(front) <= 5 else "word"


def _plain(card: Card, notetype: NotetypeDict, media_url: str) -> dict[str, object] | None:
    """Take a simple card apart, or return nothing if it isn't one."""
    output = card.render_output()
    sides = output.question_text + output.answer_text
    if "\\(" in sides or "\\[" in sides or _TYPED.search(sides):
        return None
    if not _has_default_style(card.col, notetype):
        return None
    try:
        question = _parse(output.question_text, media_url)
        answer = _parse(output.answer_text, media_url)
        hint = _hint(card, notetype, media_url)
    except _Unusual:
        return None
    is_cloze = notetype["type"] == 1
    if question.answer_at is not None:
        return None
    if is_cloze:
        if answer.answer_at is not None:
            return None
        back, details = _split_cloze(card, answer.lines, media_url)
    else:
        at = answer.answer_at
        # Something else above the line would be lost.
        if at is None or answer.lines[:at] != question.lines:
            return None
        back, details = answer.lines[at : at + 1], answer.lines[at + 1 :]

    front_text = " ".join(line.text for line in question.lines)
    back_text = " ".join(line.text for line in back)
    everything = " ".join(line.text for line in [*question.lines, *answer.lines])
    face: dict[str, object] = {
        "kind": "cloze" if is_cloze else "plain",
        "size": _size(front_text, "" if is_cloze else back_text),
        "front": {"html": "<br>".join(line.html for line in question.lines)},
        "back": {
            "html": "<br>".join(line.html for line in back),
            "details": [line.html for line in details],
        },
    }
    language = _language(front_text, everything)
    if language:
        face["lang"] = language
    if hint and hint not in face["front"]["html"]:
        face["hint"] = hint
    return face


def _split_cloze(card: Card, lines: list[_Line], media_url: str) -> tuple[list[_Line], list[_Line]]:
    """Tell the sentence from Anki's "Back Extra" field below it."""
    try:
        extra = _parse(_PLAYABLE.sub("", card.note().fields[-1]), media_url).lines
    except _Unusual:
        # So it is not on the card, or the card would be unusual too.
        return lines, []
    if extra and len(extra) < len(lines) and lines[-len(extra) :] == extra:
        return lines[: -len(extra)], lines[-len(extra) :]
    return lines, []


def _hint(card: Card, notetype: NotetypeDict, media_url: str) -> str:
    names = [field["name"] for field in notetype["flds"]]
    if "Hint" not in names:
        return ""
    value = _PLAYABLE.sub("", card.note().fields[names.index("Hint")])
    return " ".join(line.html for line in _parse(value, media_url).lines)


def _expected(card: Card, typed: str) -> str:
    """The right answer for a text box such as "cloze:Text"."""
    *filters, name = html.unescape(typed).split(":")
    note = card.note()
    if name not in note:
        return ""
    answer = _PLAYABLE.sub("", note[name]).strip()
    if "cloze" in filters:
        return html.escape(card.col.extract_cloze_for_typing(answer, card.ord + 1))
    return answer


def _framed(card: Card, notetype: NotetypeDict) -> dict[str, object]:
    """The card as its template draws it. The browser must only show this in a sandbox."""
    output = card.render_output()
    sounds = {"q": output.question_av_tags, "a": output.answer_av_tags}

    def button(match: re.Match[str]) -> str:
        side, index = match[1], int(match[2])
        if index < len(sounds[side]) and isinstance(sounds[side][index], SoundOrVideoTag):
            return (
                f'<button type="button" class="replay-button" data-audio="{side}:{index}" '
                'aria-label="Play">\u25b6\ufe0e</button>'
            )
        return ""

    def side(text: str) -> dict[str, object]:
        text = card.col.media.escape_media_filenames(text)
        return {"html": _PLAY.sub(button, text)}

    return {
        "kind": "frame",
        # Keeps the style from ending before its end.
        "css": notetype["css"].replace("</", "<\\/"),
        "cardClass": f"card card{card.ord + 1}",
        "front": side(_TYPED.sub("", output.question_text)),
        # Anki compares the typed answer with the right one here. Nothing was typed.
        "back": side(_TYPED.sub(lambda match: _expected(card, match[1]), output.answer_text)),
    }


class _TextParser(HTMLParser):
    """The words of a side, without its formatting."""

    _HIDDEN = frozenset({"script", "style", "head", "title"})
    _APART = _BLOCKS | _LISTS | {"br", "hr", "td", "th", "tr", "h1", "h2", "h3", "h4"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._inside: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._HIDDEN:
            self._inside.append(tag)
        elif tag in self._APART:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._inside:
            self._inside.remove(tag)
        elif tag in self._APART:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._inside:
            self.parts.append(data)


def _words(side: str) -> str:
    parser = _TextParser()
    parser.feed(_TYPED.sub("", _PLAY.sub("", side)))
    parser.close()
    text = " ".join("".join(parser.parts).split())
    return text if len(text) <= LIST_LENGTH else text[: LIST_LENGTH - 1].rstrip() + "…"


def card_words(card: Card) -> dict[str, str]:
    """A card in one line for a list: the front, the back, and their language."""
    output = card.render_output()
    _front, line, below = output.answer_text.partition("<hr id=answer>")
    words = {
        "front": _words(output.question_text),
        "back": _words(below if line else output.answer_text),
    }
    language = _language(words["front"], f"{words['front']} {words['back']}")
    return words | {"lang": language} if language else words


def card_face(card: Card, media_url: str) -> dict[str, object]:
    """What the browser needs to show a card."""
    notetype = card.note_type()
    face = _plain(card, notetype, media_url) or _framed(card, notetype)
    output = card.render_output()
    for side, tags in (("front", output.question_av_tags), ("back", output.answer_av_tags)):
        face[side]["audio"] = _audio(tags, media_url)
    face["autoplay"] = bool(card.autoplay())
    return face
