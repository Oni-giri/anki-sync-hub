"""A collection like the prototype's: five decks, a month of history, and cards due today."""

from __future__ import annotations

import random
import time

from anki.collection import AddNoteRequest, Collection

# Each deck has its cards for today (to review, learning, new), and a few that are not due.
DECKS = {
    "Japanese Core 2000": (28, 5, 8, 30),
    "Human anatomy": (17, 2, 2, 20),
    "World capitals": (9, 1, 0, 10),
    "Spanish verbs": (7, 1, 2, 10),
    "Music theory": (2, 0, 0, 10),
}
NOTES = {
    "Japanese Core 2000": [
        (
            "記憶",
            "memory",
            "きおく · kioku · noun",
            "記憶に残る一日だった。 It was a day to remember.",
        ),
        (
            "約束",
            "promise",
            "やくそく · yakusoku · noun",
            "約束を守ってください。 Please keep your promise.",
        ),
        (
            "曖昧",
            "vague",
            "あいまい · aimai · adjective",
            "曖昧な返事をした。 I gave a vague answer.",
        ),
        ("経験", "experience", "けいけん · keiken · noun", "いい経験になりました。"),
        ("景色", "scenery", "けしき · keshiki · noun", "窓からの景色がきれいです。"),
    ],
    "Human anatomy": [
        ("Patella", "The kneecap", "bone", "It slides in a groove at the end of the thigh bone."),
        (
            "Brachial plexus",
            "The network of nerves from the lower neck to the arm. It carries the signals for "
            "movement and feeling in the shoulder, arm and hand.",
            "nerves",
            "It starts from five roots, C5 to T1.",
        ),
    ],
    "World capitals": [("Canberra", "Capital of Australia", "Not Sydney, not Melbourne", "")],
    "Spanish verbs": [
        ("madrugar", "to get up early", "verb · regular, -ar", "Mañana toca madrugar.")
    ],
    "Music theory": [("Relative minor of C major", "A minor", "key", "")],
}


def prototype(phone: Collection) -> None:
    """Fill a phone. The numbers are the prototype's, as far as real cards can have them."""
    chance = random.Random(7)
    sched, db = phone.sched, phone.db
    today, cutoff = sched.today, sched.day_cutoff
    config = phone.decks.get_config(1)
    config["new"]["perDay"], config["rev"]["perDay"] = 8, 200
    config["new"]["bury"] = config["rev"]["bury"] = False
    phone.decks.update_config(config)
    answer_id = (cutoff - 31 * 86400) * 1000
    rows = []
    for name, (reviews, learning, new, later) in DECKS.items():
        deck = phone.decks.id(name)
        for number in range(reviews + learning + new + later):
            samples = NOTES[name]
            front, back, *rest = samples[number % len(samples)]
            note = phone.new_note(phone.models.by_name("Basic"))
            # The same front twice would be a duplicate.
            note["Front"] = front if number < len(samples) else f"{front} {number}"
            note["Back"] = "<br>".join(filter(None, [back, *rest]))
            phone.add_note(note, deck)
            [card] = note.card_ids()
            if number < reviews:
                change = f"type=2, queue=2, due={today}, ivl={chance.choice([5, 9, 30, 60])}"
            elif number < reviews + learning:
                change = f"type=1, queue=1, due={int(time.time()) - 60}, left=1001"
            elif number < reviews + learning + new:
                continue
            else:
                wait = chance.randint(1, 29)
                change = f"type=2, queue=2, due={today + wait}, ivl={wait + 10}"
            lapses = {("Japanese Core 2000", 2): 7, ("Human anatomy", 1): 5}.get((name, number), 0)
            if lapses:
                change += ", ivl=9"
            db.execute(
                f"UPDATE cards SET {change}, factor=2500, reps=4, lapses=? WHERE id=?", lapses, card
            )
            for day in chance.sample(range(1, 24), 4):
                answer_id += 1
                ease = chance.choices([1, 2, 3, 4], [9, 10, 70, 11])[0]
                at = (cutoff - day * 86400 - 40000) * 1000 + answer_id % 30_000_000
                rows.append((at, card, -1, ease, 5, 5, 2500, chance.randint(2000, 9000), 1))
    seen: set[int] = set()
    for at, *row in rows:
        while at in seen:
            at += 1
        seen.add(at)
        db.execute("INSERT INTO revlog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", at, *row)


def few(phone: Collection) -> None:
    """Three new cards of different kinds, in this order: plain, framed and cloze."""
    framed = phone.models.copy(phone.models.by_name("Basic"))
    framed["name"] = "Framed"
    framed["css"] += ".card { letter-spacing: 1px }"
    phone.models.update_dict(framed)
    for notetype, *fields in (
        ("Basic", "記憶", "memory<br>きおく"),
        ("Framed", "framed front", "framed back"),
        ("Cloze", "The {{c1::quick}} fox", "extra"),
    ):
        note = phone.new_note(phone.models.by_name(notetype))
        note.fields[: len(fields)] = fields
        phone.add_note(note, 1)


def long_day(phone: Collection) -> None:
    """300 cards answered today, 25 of them forgotten at first, and one card that is left."""
    prototype(phone)
    db = phone.db
    db.execute("DELETE FROM revlog")
    db.execute("UPDATE cards SET queue = 2, type = 2, due = ?, ivl = 30", phone.sched.today + 9)
    deck = phone.decks.id("World capitals")
    start = max((phone.sched.day_cutoff - 86400) * 1000, int(time.time() * 1000) - 3_600_000)
    for number in range(300):
        note = phone.new_note(phone.models.by_name("Basic"))
        note["Front"], note["Back"] = f"Country {number}", f"Capital {number}"
        phone.add_note(note, deck)
        [card] = note.card_ids()
        db.execute(
            "UPDATE cards SET queue = 2, type = 2, due = ?, ivl = 30, reps = 1 WHERE id = ?",
            phone.sched.today + 1,
            card,
        )
        ratings = [1, 3] if number % 12 == 0 else [2 + number % 3]
        for again, ease in enumerate(ratings):
            at = start + number * 10 + again * 5000 + again
            row = (at, card, -1, ease, 30, 5, 2500, 2400, 1)
            db.execute("INSERT INTO revlog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", *row)
    db.execute("UPDATE cards SET due = ? WHERE id = (SELECT min(id) FROM cards)", phone.sched.today)


def large(phone: Collection) -> None:
    """A deck with two subdecks and 10,000 cards, and a small one."""
    basic = phone.models.by_name("Basic")
    requests = []
    for number in range(10_000):
        note = phone.new_note(basic)
        note["Front"], note["Back"] = f"Word {number}", f"Meaning {number}"
        if number == 7777:
            note["Back"] = 'The odd one: "x" :y*'
        name = "Large::Verbs" if number % 2 else "Large::Nouns::Common"
        requests.append(AddNoteRequest(note, phone.decks.id(name)))
    phone.add_notes(requests)
    note = phone.new_note(basic)
    note["Front"], note["Back"] = "<b>Fett</b> Bold", "one<br>two"
    phone.add_note(note, phone.decks.id("Small"))
