"""Reviewing through the study API, with a real sync server and a second real client."""

from __future__ import annotations

import os
import shutil
import threading
import time
from collections.abc import Callable

import pytest
from anki import errors as anki_errors
from anki.cards import Card
from anki.collection import Collection
from anki.consts import QUEUE_TYPE_MANUALLY_BURIED, QUEUE_TYPE_SIBLING_BURIED
from anki.decks import DeckId
from fastapi.testclient import TestClient
from study_hub import ALICE, Hub, answer, reviews
from test_sync_integration import _replace_server_collection

from anki_sync_hub import study, study_review
from anki_sync_hub.study import StudyService
from anki_sync_hub.study_api import create_study_api

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_NETWORK_TESTS") != "1",
    reason="set RUN_NETWORK_TESTS=1 to permit local loopback servers",
)


class App:
    """The study app's requests, as the browser sends them."""

    def __init__(self, hub: Hub, service: StudyService | None = None):
        self.service = service or hub.service()
        # Without `with`, so that the service has no timer thread.
        self.client = TestClient(create_study_api(hub.database, self.service))
        self.sent = 0

    def get(self, path: str, **params) -> dict:
        response = self.client.get(f"/internal/study/accounts/{ALICE}/{path}", params=params)
        assert response.status_code == 200, response.text
        return self._steady(response.json())

    def post(self, path: str, body: dict | None = None, status: int = 200, **params) -> dict:
        response = self.client.post(
            f"/internal/study/accounts/{ALICE}/{path}", json=body, params=params
        )
        assert response.status_code == status, response.text
        return self._steady(response.json())

    @staticmethod
    def _steady(answer: dict) -> dict:
        """Without the download of images, which ends whenever it likes."""
        return {name: value for name, value in answer.items() if name != "gettingMedia"}

    def request(self, turn: dict, rating: int, taken: int = 4200) -> dict:
        self.sent += 1
        return {
            "answerId": f"answer-{self.sent}",
            "cardId": turn["card"]["id"],
            "reps": turn["card"]["reps"],
            "rating": rating,
            "takenMs": taken,
        }

    def answer(self, turn: dict, rating: int, taken: int = 4200, **params) -> dict:
        return self.post("answers", self.request(turn, rating, taken), **params)


@pytest.fixture
def app(hub: Hub) -> Callable[[], App]:
    return lambda: App(hub)


def _decks(**decks: list[str]) -> Callable[[Collection], None]:
    """Fill a phone. Each deck has the fronts of its cards, and "__" stands for a subdeck."""

    def prepare(phone: Collection) -> None:
        for name, fronts in decks.items():
            deck = phone.decks.id(name.replace("__", "::"))
            for front in fronts:
                note = phone.new_note(phone.models.by_name("Basic"))
                note["Front"] = front
                phone.add_note(note, deck)

    return prepare


def _replace(hub: Hub, phone: Collection) -> None:
    """Another client adds a field, which makes every other client download everything."""
    _replace_server_collection(phone, hub.path, keep_notes=True)
    phone.close()
    phone.reopen()


def test_another_client_gets_every_review_with_its_rating_and_time(hub: Hub, app) -> None:
    phone = hub.phone(notes=5)
    study_app = app()
    turn = study_app.get("next")
    sent = []
    for rating, taken in ((1, 900), (2, 4200), (3, 59_000), (4, 3_600_000)):
        sent.append([turn["card"]["id"], rating, min(taken, 60_000)])
        before = int(time.time() * 1000)
        turn = study_app.answer(turn, rating, taken)
    assert study_app.post("sync")["unsent"] == 0
    hub.sync(phone)
    assert reviews(phone) == sent
    assert before <= phone.db.scalar("SELECT max(id) FROM revlog") <= time.time() * 1000
    assert phone.db.list("SELECT reps FROM cards WHERE reps > 0") == [1, 1, 1, 1]


def test_an_answer_sent_twice_counts_once(hub: Hub, app) -> None:
    hub.phone(notes=3)
    study_app = app()
    turn = study_app.get("next")
    request = study_app.request(turn, 3)
    first = study_app.post("answers", request)
    assert study_app.post("answers", request) == first

    # At the same time, and with different answer ids, as after a double tap.
    requests = [study_app.request(first, 1), study_app.request(first, 1)]
    for pair in ([requests[0], requests[0]], requests):
        threads = [
            threading.Thread(target=study_app.client.post, args=(url,), kwargs={"json": body})
            for body in pair
            for url in [f"/internal/study/accounts/{ALICE}/answers"]
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    # An app that doesn't say how often the card was answered can't answer it twice either.
    with study_app.service.open(ALICE) as session:
        answer(session.collection)
    body = study_app.request(study_app.get("next"), 3)
    del body["reps"]
    study_app.post("answers", body)
    study_app.post("answers", body | {"answerId": "another"}, status=409)
    with study_app.service.open(ALICE) as session:
        assert [ease for _card, ease, _taken in reviews(session.collection)] == [3, 1, 3, 3]


def test_an_answer_repeated_after_a_restart_counts_once(hub: Hub, app) -> None:
    hub.phone(notes=1)
    study_app = app()
    # Again brings the only card back at once, so it looks the same as before.
    answered = study_app.request(study_app.get("next"), 1)
    study_app.post("answers", answered)
    study_app.service.stop()

    study_app = app()
    study_app.get("next")
    turn = study_app.post("answers", answered, status=409)
    assert turn["detail"] == "This card was already answered on another device."
    assert turn["card"]["id"] == answered["cardId"]

    # This one never arrived before the service stopped, and nothing was handed out since.
    study_app.service.stop()
    study_app = app()
    study_app.answer(turn, 3)
    with study_app.service.open(ALICE) as session:
        assert [ease for _card, ease, _taken in reviews(session.collection)] == [1, 3]


def test_a_wrong_card_changes_nothing_and_keeps_undo(hub: Hub, app) -> None:
    hub.phone(notes=3)
    study_app = app()
    first = study_app.get("next")
    second = study_app.answer(first, 3)
    for wrong in (first["card"]["id"], 12345):
        refused = study_app.post(
            "answers", study_app.request(second, 3) | {"cardId": wrong}, status=409
        )
        assert refused.pop("detail")
        assert refused | {"now": second["now"]} == second
    with study_app.service.open(ALICE) as session:
        assert len(reviews(session.collection)) == 1
    undone = study_app.post("undo", {"answerId": second["undo"]["answerId"]})
    assert undone["card"] == first["card"]


def test_ratings_outside_one_to_four_are_refused(hub: Hub, app) -> None:
    hub.phone(notes=1)
    study_app = app()
    turn = study_app.get("next")
    for rating in (0, 5, -1, "3", 3.0, True, None):
        study_app.post("answers", study_app.request(turn, rating), status=422)
    with study_app.service.open(ALICE) as session:
        assert reviews(session.collection) == []


def test_undo_works_across_two_decks_and_ends_at_a_sync(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_decks(A=["a"], B=["b"]))
    study_app = app()
    turns = [study_app.get("next")]
    assert turns[0]["undo"] is None
    for rating in (4, 4):
        turns.append(study_app.answer(turns[-1], rating))
    assert [turn["state"] for turn in turns] == ["card", "card", "finished"]
    assert [turn["card"]["deckName"] for turn in turns[:2]] == ["A", "B"]

    turn = turns[-1]
    # Only the last answer, and not one that the user doesn't mean.
    study_app.post("undo", {"answerId": turns[1]["undo"]["answerId"]}, status=409)
    assert study_app.get("next")["undo"] == turn["undo"]
    for expected in reversed(turns[:2]):
        request = {"answerId": turn["undo"]["answerId"]}
        turn = study_app.post("undo", request)
        assert (turn["card"], turn["undo"]) == (expected["card"], expected["undo"])
        # The first response can get lost, and the request comes again.
        assert study_app.post("undo", request) | {"now": turn["now"]} == turn
    with study_app.service.open(ALICE) as session:
        assert reviews(session.collection) == []
    study_app.post("undo", status=409)

    turn = study_app.answer(turn, 3)
    assert turn["undo"]["rating"] == 3
    study_app.post("sync")
    assert study_app.get("next")["undo"] is None
    study_app.post("undo", status=409)
    hub.sync(phone)
    assert [ease for _card, ease, _taken in reviews(phone)] == [3]


def test_undo_goes_back_as_far_as_the_engine_can(hub: Hub, app) -> None:
    hub.phone(
        notes=40,
        prepare=lambda phone: phone.decks.update_dict(phone.decks.get(1) | {"newLimit": 40}),
    )
    study_app = app()
    turn = study_app.get("next")
    for _ in range(35):
        turn = study_app.answer(turn, 4)
    undone = 0
    while turn["undo"]:
        turn = study_app.post("undo", {"answerId": turn["undo"]["answerId"]})
        undone += 1
    assert undone == 30
    with study_app.service.open(ALICE) as session:
        assert len(reviews(session.collection)) == 35 - undone


def test_a_dead_sync_server_stops_neither_the_review_nor_undo(hub: Hub, app) -> None:
    phone = hub.phone(notes=3)
    study_app = app()
    turn = study_app.get("next")
    hub.stop_server()
    turn = study_app.answer(turn, 3)
    assert study_app.post("sync")["syncFailed"] is True
    turn = study_app.answer(turn, 1)
    assert (turn["unsent"], turn["undo"]["rating"]) == (2, 1)
    turn = study_app.post("undo")
    assert (turn["unsent"], turn["undo"]["rating"]) == (1, 3)
    study_app.answer(turn, 4)
    hub.start_server()
    assert study_app.post("sync")["unsent"] == 0
    hub.sync(phone)
    assert [ease for _card, ease, _taken in reviews(phone)] == [3, 4]


def test_a_server_that_hangs_is_not_asked_at_every_answer(hub: Hub, app, monkeypatch) -> None:
    hub.phone(notes=3)
    study_app = app()
    turn = study_app.get("next")
    asked = []

    def hang(_self, _auth, **_kwargs):
        asked.append(hub.time)
        time.sleep(0.05)
        raise anki_errors.NetworkError("", None, None, None)

    monkeypatch.setattr(study, "SLOW_SYNC_SECONDS", 0.01)
    with monkeypatch.context() as patch:
        patch.setattr(Collection, "sync_collection", hang)
        study_app.post("sync")
        assert len(asked) == 0
        turn = study_app.answer(turn, 3)
        study_app.post("sync")
        for _ in range(2):
            turn = study_app.answer(turn, 3)
        assert len(asked) == 1
        hub.time += 60
        study_app.get("next")
        assert len(asked) == 2
    hub.time += 60
    assert study_app.get("next")["unsent"] == 0


def test_decks_come_one_after_another_with_their_subdecks(hub: Hub, app) -> None:
    hub.phone(prepare=_decks(B=["b"], A__Sub=["a sub"], A=["a"], Empty=[]))
    study_app = app()
    turn = study_app.get("next")
    assert turn["counts"] == {"review": 0, "learning": 0, "new": 3, "done": 0}
    decks = []
    while turn["state"] == "card":
        decks.append(turn["card"]["deckName"])
        turn = study_app.answer(turn, 4)
    assert sorted(decks[:2]) == ["A", "A::Sub"]
    assert decks[2] == "B"
    assert turn["counts"] == {"review": 0, "learning": 0, "new": 0, "done": 3}
    assert "card" not in turn


def test_one_deck_leaves_the_others_alone(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_decks(A=["a"], B=["b1", "b2"]))
    deck = phone.decks.id_for_name("B")
    study_app = app()
    turn = study_app.get("next", deck=deck)
    for _ in range(2):
        assert turn["card"]["deckName"] == "B"
        turn = study_app.answer(turn, 4, deck=deck)
    assert (turn["state"], turn["counts"]["done"]) == ("finished", 2)
    # Undo stays in the deck.
    turn = study_app.post("undo", deck=deck)
    assert (turn["card"]["deckName"], turn["counts"]["new"]) == ("B", 1)
    for missing in (0, 999):
        response = study_app.client.get(
            f"/internal/study/accounts/{ALICE}/next", params={"deck": missing}
        )
        assert response.status_code in {404, 422}


def test_learning_cards_that_come_back_later_are_announced(hub: Hub, app) -> None:
    def slow_steps(phone: Collection) -> None:
        config = phone.decks.get_config(1)
        config["new"]["delays"] = [60.0, 120.0]
        phone.decks.update_config(config)

    hub.phone(notes=2, prepare=slow_steps)
    study_app = app()
    turn = study_app.answer(study_app.get("next"), 1)
    # The first card comes back in an hour. Tests must not depend on the day ending before.
    with study_app.service.open(ALICE) as session:
        tomorrow = session.collection.sched.day_cutoff
    turn = study_app.answer(turn, 4)
    if time.time() + 3700 < tomorrow:
        assert (turn["state"], turn["nextCards"]) == ("waiting", 1)
        assert 3500 < turn["nextAt"] - time.time() <= 4600
        assert turn["counts"]["done"] == 1


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("<\u20681\u2069m", "Under 1 min"),
        ("<\u206810\u2069m", "Under 10 min"),
        ("\u206810\u2069m", "10 min"),
        ("\u206845\u2069s", "45 sec"),
        ("\u20681\u2069h", "1 hour"),
        ("\u20681.5\u2069h", "1.5 hours"),
        ("\u20681\u2069d", "1 day"),
        ("\u20688\u2069d", "8 days"),
        ("\u20681.2\u2069mo", "1.2 months"),
        ("\u20682\u2069y", "2 years"),
        ("(end)", "(end)"),
    ],
)
def test_button_times_are_written_out(label: str, expected: str) -> None:
    assert study_review._spoken(label) == expected


def test_button_times_come_from_the_engine(hub: Hub, app) -> None:
    hub.phone(notes=1)
    times = app().get("next")["card"]["times"]
    assert times == ["Under 1 min", "Under 6 min", "Under 10 min", "4 days"] or (
        times[:3] == ["Under 1 min", "Under 6 min", "Under 10 min"] and times[3].endswith("days")
    )


def test_a_card_answered_elsewhere_is_replaced_by_the_next(hub: Hub, app) -> None:
    phone = hub.phone(notes=2)
    study_app = app()
    turn = study_app.get("next")
    first = turn["card"]["id"]
    assert answer(phone) == first
    hub.sync(phone)
    hub.time += 60
    with study_app.service.open(ALICE, fresh=True):
        pass
    turn = study_app.post("answers", study_app.request(turn, 3), status=409)
    assert turn["card"]["id"] != first
    study_app.answer(turn, 3)


def test_an_answer_after_the_day_has_changed_is_accepted(hub: Hub, app) -> None:
    hub.phone(notes=1, prepare=lambda phone: phone.sched.set_due_date(phone.find_cards(""), "0"))
    study_app = app()
    turn = study_app.get("next")
    with study_app.service.open(ALICE) as session:
        # As if the card had been handed out yesterday.
        session.handed.states.current.normal.review.elapsed_days += 1
    study_app.answer(turn, 3)
    with study_app.service.open(ALICE) as session:
        assert [ease for _card, ease, _taken in reviews(session.collection) if ease] == [3]


def test_the_end_of_a_review_shows_what_happened(hub: Hub, app) -> None:
    hub.phone(prepare=_decks(A=["a1", "a2", "a3"], B=["b"]))
    study_app = app()
    deck = hub.phones[0].decks.id_for_name("A")
    study_app.answer(study_app.get("next", deck=hub.phones[0].decks.id_for_name("B")), 4)
    turn = study_app.get("next", deck=deck)
    since = turn["now"]
    assert abs(since - time.time() * 1000) < 2000
    forgotten = turn["card"]["id"]
    # Forgotten first, then known: the first answer counts.
    for rating in (1, 4, 2, 4, 4):
        turn = study_app.answer(turn, rating, 30_000, deck=deck)
    assert turn["state"] == "finished"

    done = study_app.get("session", since=since, deck=deck)
    assert [card["rating"] for card in done["cards"]] == [1, 4, 2]
    assert done["cards"][0]["id"] == forgotten
    assert (done["cards"][0]["front"], done["cards"][0]["back"]) == ("a1", "")
    # Five answers of half a minute.
    assert (done["deck"], done["left"], done["next"], done["minutes"]) == ("A", 0, None, 2)
    assert done["streak"] == 1
    whole_day = study_app.get("session", since=turn["dayStart"])
    assert len(whole_day["cards"]) == 4
    assert study_app.get("session", since=turn["now"] + 60_000)["cards"] == []


def test_the_end_of_a_review_offers_the_next_deck(hub: Hub, app) -> None:
    hub.phone(prepare=_decks(A=["a"], B=["b"], C=["c1", "c2"]))
    study_app = app()
    deck = hub.phones[0].decks.id_for_name("A")
    turn = study_app.answer(study_app.get("next", deck=deck), 4, deck=deck)
    done = study_app.get("session", since=turn["dayStart"], deck=deck)
    assert done["left"] == 3
    assert (done["next"]["name"], done["next"]["cards"]) == ("C", 2)


# The replay after another client replaced the collection


def test_unsent_answers_are_replayed_and_the_skipped_ones_counted(hub: Hub, app) -> None:
    phone = hub.phone(notes=6)
    study_app = app()
    turn = study_app.get("next")
    sent = []
    for rating in (1, 2, 3, 4, 3):
        sent.append([turn["card"]["id"], rating, 4200 + rating])
        turn = study_app.answer(turn, rating, 4200 + rating)
    with study_app.service.open(ALICE) as session:
        times = session.collection.db.list("SELECT id FROM revlog ORDER BY id")

    # Meanwhile, another client deletes one of these cards, reviews one, pauses one, and adds a
    # field.
    deleted, reviewed, paused = (sent[index][0] for index in (1, 2, 3))
    phone.remove_notes([phone.get_card(deleted).nid])
    card = phone.get_card(reviewed)
    card.start_timer()
    phone.sched.answerCard(card, 2)
    phone.sched.suspend_cards([paused])
    newer = phone.db.list("SELECT id FROM revlog")
    _replace(hub, phone)

    state = study_app.post("sync")
    assert (state["unsent"], state["skippedAnswers"], state["syncFailed"]) == (0, 2, False)
    hub.sync(phone)
    kept = [0, 3, 4]
    assert phone.db.list("SELECT id FROM revlog ORDER BY id") == sorted(
        newer + [times[index] for index in kept]
    )
    for index in kept:
        row = phone.db.first("SELECT cid, ease, time FROM revlog WHERE id = ?", times[index])
        assert row == sent[index]
    assert phone.get_card(paused).queue == -1

    # The app says so until it has shown it, also after a restart.
    study_app.service.stop()
    study_app = app()
    assert study_app.get("next")["skippedAnswers"] == 2
    assert "skippedAnswers" not in study_app.post("seen", {"skippedAnswers": 2})
    assert "skippedAnswers" not in study_app.get("next")


def test_two_unsent_answers_of_one_card_are_both_replayed(hub: Hub, app) -> None:
    phone = hub.phone(notes=1)
    study_app = app()
    turn = study_app.answer(study_app.get("next"), 1)
    turn = study_app.answer(turn, 3)
    _replace(hub, phone)
    assert "skippedAnswers" not in study_app.post("sync")
    hub.sync(phone)
    assert [ease for _card, ease, _taken in reviews(phone)] == [1, 3]


@pytest.mark.parametrize("moment", ["before the download", "after it", "between two answers"])
def test_a_replay_survives_a_crash(hub: Hub, app, monkeypatch, moment: str) -> None:
    phone = hub.phone(notes=4)
    study_app = app()
    turn = study_app.get("next")
    for rating in (1, 3, 4):
        turn = study_app.answer(turn, rating)
    with study_app.service.open(ALICE) as session:
        expected = reviews(session.collection)
    _replace(hub, phone)

    class Crash(BaseException):
        pass

    replay = study._replay_answer
    replayed = []

    def crash(*args):
        if moment == "between two answers" and not replayed:
            replayed.append(args)
            return replay(*args)
        raise Crash

    def no_download(*_args):
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(study, "_replay_answer", crash)
        if moment == "before the download":
            patch.setattr(StudyService, "_download", no_download)
        with pytest.raises(Crash):
            study_app.service.push(ALICE)
    # Nothing is written after a crash, so take the files as they are.
    folder = hub.path / "study" / str(ALICE)
    shutil.copytree(folder, hub.path / "crashed" / str(ALICE))
    restarted = StudyService(
        hub.path / "crashed", hub.endpoint, hub.database, clock=lambda: hub.time
    )
    hub.services.append(restarted)
    restarted.start()
    restarted.tick()
    [session] = restarted._all_sessions()
    assert (session.unsent, session.saved.skipped_answers, session.failed) == (0, 0, False)
    hub.sync(phone)
    assert reviews(phone) == expected


def test_replayed_answers_wait_if_the_server_dies_again(hub: Hub, app, monkeypatch) -> None:
    phone = hub.phone(notes=2)
    study_app = app()
    study_app.answer(study_app.get("next"), 3)
    _replace(hub, phone)
    download = Collection.full_upload_or_download

    def then_stop(self, **kwargs):
        result = download(self, **kwargs)
        hub.stop_server()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(Collection, "full_upload_or_download", then_stop)
        state = study_app.post("sync")
    assert (state["unsent"], state["syncFailed"]) == (1, True)
    hub.start_server()
    assert study_app.post("sync")["unsent"] == 0
    hub.sync(phone)
    assert len(reviews(phone)) == 1


def test_a_card_can_be_answered_after_its_collection_was_replaced(hub: Hub, app) -> None:
    phone = hub.phone(notes=2)
    study_app = app()
    turn = study_app.answer(study_app.get("next"), 3)
    _replace(hub, phone)
    study_app.post("sync")
    study_app.answer(turn, 4)
    study_app.post("sync")
    hub.sync(phone)
    assert [ease for _card, ease, _taken in reviews(phone)] == [3, 4]


def _pull(hub: Hub, study_app) -> None:
    hub.time += 60
    with study_app.service.open(ALICE, fresh=True):
        pass


def _clock_before_four(monkeypatch, seconds: int) -> None:
    """Use a time zone where the day ends in some seconds."""
    now = time.gmtime()
    ahead = now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec - (4 * 3600 - seconds)
    ahead = (ahead + 43200) % 86400 - 43200
    hours, rest = divmod(abs(ahead), 3600)
    monkeypatch.setenv("TZ", f"XXX{'-+'[ahead >= 0]}{hours}:{rest // 60:02}:{rest % 60:02}")
    time.tzset()
    time.sleep(study.TIMEZONE_CACHE_SECONDS)


def test_undo_after_the_day_has_changed(hub: Hub, app, monkeypatch) -> None:
    def prepare(phone: Collection) -> None:
        _decks(A=["a1", "a2"])(phone)
        phone.crt -= 2 * 86400

    hub.phone(prepare=prepare)
    _clock_before_four(monkeypatch, 4)
    study_app = app()
    turn = study_app.answer(study_app.get("next"), 4)
    assert turn["undo"]
    with study_app.service.open(ALICE) as session:
        time.sleep(session.collection.sched.day_cutoff - time.time() + 1)

    # The engine would panic here, and then refuse everything until the service restarts.
    study_app.post("undo", {"answerId": turn["undo"]["answerId"]}, status=409)
    done = study_app.answer(turn, 4)
    assert done["state"] == "finished"
    assert study_app.post("undo")["card"]["id"] == turn["card"]["id"]


def _filtered(phone: Collection, search: str, deck: int = 0) -> int:
    """A filtered deck that doesn't reschedule its cards."""
    filtered = phone.sched.get_or_create_filtered_deck(DeckId(deck))
    filtered.name = "Filtered"
    filtered.config.reschedule = False
    filtered.config.preview_again_secs = 60
    del filtered.config.search_terms[1:]
    filtered.config.search_terms[0].search = search
    filtered.config.search_terms[0].limit = 10
    return phone.sched.add_or_update_filtered_deck(filtered).id


def test_a_deck_that_does_not_reschedule(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        _decks(A=["a1", "a2"])(phone)
        _filtered(phone, "deck:A")
        phone.set_config("collapseTime", 0)

    deck = hub.phone(prepare=prepare).decks.id_for_name("Filtered")
    study_app = app()
    first = study_app.get("next", deck=deck)
    again = study_app.request(first, 1)
    second = study_app.post("answers", again, deck=deck)
    assert second["counts"]["done"] == 0
    good = study_app.request(second, 3)
    turn = study_app.post("answers", good, deck=deck)
    assert (turn["state"], turn["nextCards"]) == ("waiting", 1)
    assert 50 < turn["nextAt"] - time.time() < 90

    # Such an answer doesn't count in the card, and must still not be taken twice.
    study_app.service.stop()
    study_app = app()
    study_app.post("answers", good, status=409, deck=deck)
    study_app.post("answers", again, status=409, deck=deck)
    with study_app.service.open(ALICE) as session:
        assert len(reviews(session.collection)) == 2
        assert session.collection.get_card(good["cardId"]).reps == 0


def test_a_late_repeat_does_not_disturb_another_deck(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_decks(A=["a1", "a2"], B=["b1", "b2"]))
    a, b = phone.decks.id_for_name("A"), phone.decks.id_for_name("B")
    study_app = app()
    request = study_app.request(study_app.get("next", deck=a), 4)
    second = study_app.post("answers", request, deck=a)
    other = study_app.get("next", deck=b)
    assert study_app.post("answers", request, deck=a) == second
    study_app.answer(other, 4, deck=b)


def test_a_repeat_gets_the_same_card_and_the_state_of_now(hub: Hub, app) -> None:
    hub.phone(notes=3)
    study_app = app()
    request = study_app.request(study_app.get("next"), 3)
    first = study_app.post("answers", request)
    assert (first["undo"]["answerId"], first["unsent"]) == (request["answerId"], 1)
    study_app.post("sync")
    repeat = study_app.post("answers", request)
    assert (repeat["card"], repeat["undo"], repeat["unsent"]) == (first["card"], None, 0)


def test_an_unknown_deck_changes_nothing(hub: Hub, app) -> None:
    hub.phone(notes=2)
    study_app = app()
    turn = study_app.get("next")
    study_app.post("answers", study_app.request(turn, 3), status=404, deck=999)
    with study_app.service.open(ALICE) as session:
        assert reviews(session.collection) == []
    study_app.answer(turn, 3)
    study_app.post("undo", status=404, deck=999)
    with study_app.service.open(ALICE) as session:
        assert len(reviews(session.collection)) == 1


def test_a_refused_answer_gets_a_card_that_can_be_studied(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_decks(A=["a1", "a2"], B=["b1", "b2", "b3"]))
    a, b = phone.decks.id_for_name("A"), phone.decks.id_for_name("B")
    study_app = app()
    tab = study_app.get("next", deck=a)
    handed = study_app.get("next", deck=b)
    # Another tab asked for a card of another deck.
    refused = study_app.post("answers", study_app.request(tab, 3), status=409, deck=a)
    assert refused["card"] == tab["card"]

    for change in (
        lambda card: phone.sched.suspend_cards([card["id"]]),
        lambda card: phone.remove_notes([card["noteId"]]),
    ):
        handed = study_app.get("next", deck=b)
        time.sleep(1.1)
        change(handed["card"])
        hub.sync(phone)
        _pull(hub, study_app)
        refused = study_app.post("answers", study_app.request(tab, 3), status=409, deck=b)
        assert refused["card"]["id"] != handed["card"]["id"]


def test_a_repeated_undo_after_the_card_is_gone(hub: Hub, app) -> None:
    phone = hub.phone(notes=3)
    study_app = app()
    turn = study_app.answer(study_app.get("next"), 4)
    request = {"answerId": turn["undo"]["answerId"]}
    undone = study_app.post("undo", request)
    phone.remove_notes([undone["card"]["noteId"]])
    hub.sync(phone)
    _pull(hub, study_app)
    assert study_app.post("undo", request)["card"]["id"] != undone["card"]["id"]


def test_choosing_decks_pushes_an_answer_out_of_the_undo_history(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_decks(A=["a1", "a2"], B=["b1", "b2"]))
    a, b = phone.decks.id_for_name("A"), phone.decks.id_for_name("B")
    study_app = app()
    turn = study_app.answer(study_app.get("next", deck=a), 4, deck=a)
    for _ in range(14):
        study_app.get("next", deck=b)
        turn = study_app.get("next", deck=a)
    assert turn["undo"]
    study_app.get("next", deck=b)
    assert study_app.get("next", deck=a)["undo"] is None


def test_undo_is_not_offered_after_a_sync(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_decks(A=["a1", "a2"], B=["b1", "b2"]))
    a, b = phone.decks.id_for_name("A"), phone.decks.id_for_name("B")
    study_app = app()
    study_app.answer(study_app.get("next", deck=a), 4, deck=a)
    study_app.post("sync")
    # The chosen deck can be undone again, and the answer can't.
    assert study_app.get("next", deck=b)["undo"] is None


@pytest.mark.parametrize("path", ["sync", "seen"])
def test_one_request_tries_a_broken_server_once(hub: Hub, app, monkeypatch, path: str) -> None:
    hub.phone(notes=2)
    study_app = app()
    study_app.answer(study_app.get("next"), 3)
    hub.stop_server()
    tries = []
    sync_collection = Collection.sync_collection

    def counted(self, *args, **options):
        tries.append(1)
        return sync_collection(self, *args, **options)

    monkeypatch.setattr(Collection, "sync_collection", counted)
    study_app.post("sync")
    tries.clear()
    assert study_app.post(path, {})["syncFailed"] is True
    assert len(tries) == 1


def test_replaying_respects_what_another_client_did_to_a_card(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        _decks(A=["a", "b", "c", "d", "e"])(phone)
        phone.sched.set_due_date(phone.find_cards(""), "0")

    phone = hub.phone(prepare=prepare)
    study_app = app()
    turn, cards = study_app.get("next"), []
    while turn["state"] == "card":
        cards.append(turn["card"]["id"])
        turn = study_app.answer(turn, 4)
    by_hand, with_sibling, forgotten, moved, rescheduled = cards
    phone.sched.bury_cards([by_hand], manual=True)
    phone.sched.bury_cards([with_sibling], manual=False)
    phone.sched.schedule_cards_as_new([forgotten])
    phone.sched.set_due_date([moved], "10")
    # New FSRS settings add such a row to every card.
    row = (phone.db.scalar("SELECT max(id) FROM revlog") + 1, rescheduled)
    phone.db.execute("INSERT INTO revlog VALUES (?, ?, -1, 0, 1, 1, 0, 0, 5)", *row)
    _replace(hub, phone)

    state = study_app.post("sync")
    assert (state["unsent"], state["skippedAnswers"]) == (0, 2)
    hub.sync(phone)
    answered = [phone.get_card(card).reps for card in cards]
    assert answered == [1, 1, 0, 0, 1]
    assert phone.get_card(by_hand).queue == QUEUE_TYPE_MANUALLY_BURIED
    assert phone.get_card(with_sibling).queue == QUEUE_TYPE_SIBLING_BURIED


def test_replaying_answers_of_a_deck_that_does_not_reschedule(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        _decks(A=["a", "b", "c"])(phone)
        cards = phone.find_cards("")
        _filtered(phone, f"cid:{cards[1]},{cards[2]}")

    phone = hub.phone(prepare=prepare)
    deck = phone.decks.id_for_name("Filtered")
    study_app = app()
    counted = study_app.get("next", deck=phone.decks.id_for_name("A"))["card"]["id"]
    study_app.answer(study_app.get("next"), 4)
    seen = []
    for _ in range(2):
        turn = study_app.get("next", deck=deck)
        seen.append(turn["card"]["id"])
        study_app.answer(turn, 1, deck=deck)
    # The first card comes into the filtered deck, and the last one leaves it.
    _filtered(phone, f"cid:{counted},{seen[0]}", deck)
    _replace(hub, phone)

    state = study_app.post("sync")
    assert (state["unsent"], state["skippedAnswers"]) == (0, 1)
    hub.sync(phone)
    # The answer that counts is kept, so its card had to leave.
    assert (phone.get_card(counted).odid, phone.get_card(counted).reps) == (0, 1)
    assert (phone.get_card(seen[0]).did, phone.get_card(seen[0]).reps) == (deck, 0)
    assert (phone.get_card(seen[1]).queue, phone.get_card(seen[1]).reps) == (0, 0)


def test_the_engine_still_has_the_private_methods(hub: Hub) -> None:
    phone = hub.phone(notes=1)
    [card_id] = phone.find_cards("")
    states = study.scheduling_states(phone, card_id)
    assert states.current.normal.WhichOneof("kind") == "new"
    assert isinstance(phone.get_card(card_id), Card)
