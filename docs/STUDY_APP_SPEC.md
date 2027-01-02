# Study app: specification

A browser app for reviewing Anki cards, built into Anki Sync Hub. It opens at `/study` on the same
server, uses the real collection, and looks like the prototype in
[`design/study-app`](../design/study-app/README.md).

Written on 2 January 2027 against version 0.1.14 and `anki` 26.8.1.

## 0. Start here

For the agent who builds this:

1. Read this file, then `design/study-app/README.md`, then
   `src/anki_sync_hub/static/omakase/AGENTS.md`.
2. Open `design/study-app/prototype/index.html` in a browser and use it on every screen. It shows
   how each control behaves.
3. Open one GitHub issue for each task in [section 11](#11-tasks), with its "done when" list.
   Work in that order, one pull request per task.
4. If this file is silent or wrong about something, write it in the issue and choose the option that
   can't lose a review. Don't change a rule marked **Must** without asking the owner.

Which source wins when two disagree:

| Question | Source |
| --- | --- |
| What data means, what is stored, what the API does | this file |
| How it looks, what the words say, what a control does | the prototype |
| Which colour, radius, button or dialog to use | Omakase, in `static/omakase` |

[Section 8](#8-where-the-app-differs-from-the-prototype) lists the places where this file
overrides the prototype on purpose.

## 1. Goal and scope

The owner opens `/study` on a computer or phone, reviews today's cards, and finds the same progress
in Anki Desktop, AnkiDroid and AnkiMobile after they sync.

**In version 1**

- Seven screens: Today, Study, End of the day, Decks, Add, Slipping, Progress.
- Light and dark, 1280 px down to 320 px, keyboard and touch.
- Basic, reversed and cloze cards, with images and audio.
- Any other card, shown exactly as its Anki template draws it.

**Not in version 1**

- Working without a connection. The Anki apps do that, on the same collection.
- A scheduler of our own. Anki's engine makes every scheduling decision.
- Editing note types, templates or deck options, except the number of new cards a day.
- JavaScript inside card templates, and LaTeX images. MathJax comes in task 10.
- Typing the answer. Those cards are shown, without the text box.
- Sign-in for people other than the hub's owner.

## 2. Rules that must hold

1. **Must: an answer is never lost silently.** Once the server has confirmed an answer, it survives
   a restart, a failed sync and a full download. If one can't be kept, the app says how many and why.
2. **Must: the server's collection is never written directly.** The app is one more Anki client and
   uses the normal sync protocol. This is constraint 2 in `EXECUTION_PLAN.md`.
3. **Must: never upload a whole collection, and never cause a full sync.** So never add, remove or
   reorder fields, and never change templates. Adding a field on one client forces a full sync on every
   other.
4. **Must: card HTML is untrusted.** Shared decks can contain anything. No script from a card may
   run, and card styles may not reach the app.
5. **Must: nothing new is open without a login.** `/study` and `/api/study` stay behind the owner's
   session, and on Umbrel behind Umbrel's login. `PROXY_AUTH_WHITELIST` does not change, and
   `tests/test_packaging.py` keeps passing as it is.
6. **Must: the existing REST API and MCP tools keep working** while the study app is in use.
7. Card text, answers and file names never go into logs, metrics or the audit log.

## 3. How it fits into the hub

```text
browser
  │  /study            page and files              owner session cookie
  │  /api/study/...    JSON and media
  ▼
web service  (main.py)        checks the session and the origin, adds the internal key
  │  /internal/study/...
  ▼
mcp service  (study_api.py → study.py)     one open collection per account
  │  Anki's sync protocol
  ▼
sync service  ◄──── Anki Desktop, AnkiDroid, AnkiMobile
```

The study code runs in the existing `mcp` service, because that is where `anki` is already loaded.
There is no new container.

### New files

| File | What it holds |
| --- | --- |
| `src/anki_sync_hub/study.py` | `StudyService`: open collections, locks, sync, undo, queries |
| `src/anki_sync_hub/study_cards.py` | Turns a rendered card into a safe face ([section 6](#6-showing-a-card)) |
| `src/anki_sync_hub/study_api.py` | The routes, mounted at `/internal/study` |
| `src/anki_sync_hub/static/study/` | `index.html`, `study.css`, ES modules, `vendor/` |
| `tests/test_study*.py` | See [section 12](#12-tests) |

### Its own copy of the collection

The app keeps a replica in `data/study/<sync_user_id>/collection.anki2`, separate from
`data/automation`. They can't share one: the automation client throws its replica away whenever a
push fails, which is right for API calls and would lose reviews here. Add `study_dir` to `Settings`
and to `ensure_directories()`, and count its size in `/api/status`.

### The internal key

Port 8082 is reachable by other containers on Umbrel's network, so `/internal/study` needs its own
check.

- Database migration 4 creates a random 32-byte key in `runtime_state` under `study_key`.
- The web service sends it as `X-Study-Key`. The mcp service compares it with
  `hmac.compare_digest` and answers `401` otherwise.
- Requests for `/internal/study` go through this check in place of `BearerTokenMiddleware`. An
  access token does not open them, and the key does not open `/api/v1` or `/mcp`.
- The web service removes `X-Study-Key`, `Cookie` and `Authorization` from what the browser sent
  before it forwards a request. `proxy_sync_request` needs a parameter for this.

### Routes in the web service

- `GET /study` and `GET /study/{anything}` return `static/study/index.html`. Register them before
  the catch-all route, which would return the admin page.
- `/api/study/{path}` requires the owner session and forwards to `/internal/study/{path}`. The
  existing origin check already covers it, because the path starts with `/api/` and not `/api/v1/`.
- On `/study` pages only, the content security policy has `style-src 'self' 'unsafe-inline'`. Card
  frames inherit the page's policy, and without it a card loses its own styling. Both cases were tested
  in Chrome. `script-src 'self'` does not change.

### Frontend

Keep the hub's approach: plain files and no build step. Use **Preact with htm**, as vendored ES
modules in `static/study/vendor/` with their licences. Set styles through Preact `style` objects.

- Start `study.css` from `design/study-app/prototype/app.css`.
- Take buttons, fields, tabs, keys, dialogs, toasts and icons from Omakase.
- Follow the system's light or dark setting with `Omakase.theme(root, "grove", "auto")`. The button in
  the header overrides it and is remembered in `localStorage`. Read and write storage in `try`.
- Each screen has an address: `/study`, `/study/review`, `/study/decks/<id>`, `/study/add`,
  `/study/slipping`, `/study/progress`. Back and Forward work.

## 4. Sync, undo and time

This is the part that can lose data. Build and test it first.

### What the engine does

Each of these was tested on `anki` 26.8.1 with the official sync server.

| Behaviour | What it means here |
| --- | --- |
| Syncing clears the undo history | Don't sync after each answer |
| A rejected answer also clears the undo history | Check an answer before handing it to the engine |
| Sending the same answer twice fails with `card was modified` | The engine won't count it twice, but the app must handle the retry itself |
| Unsent answers survive closing and reopening the collection | They are safe on disk before they are synced |
| Choosing a deck adds `Select Deck` to the undo history | Undo must step over it |
| If two clients review the same card, both reviews stay in the history and the later one sets the card | Nothing to build |
| A full sync replaces the local copy, unsent answers included | See "When Anki asks for a full sync" |
| The day starts at 4:00 in the time zone the process had when the collection was opened | See "The day" |

Speed is not a concern. With 30,000 cards and 180,000 reviews on a test machine, an answer plus the
next card took under 1 ms, the deck list 6 ms and the statistics 54 ms. An Umbrel is slower.

### When to sync

Keep one collection open per account, with one lock. Any call that touches the collection holds the
lock, including the sync itself.

- **Pull** when the collection is opened, and when Today is requested and the last sync is more than
  60 seconds old and nothing is unsent.
- **Push at once** after any change other than an answer: adding, editing, setting aside, the number
  of new cards. So only answers can ever be unsent.
- **Push answers** when the user leaves Study, when the last card is done, and when two minutes pass
  without a request. The two-minute timer runs on the server, because a closed tab can't be relied on.
- **Close** the collection after ten minutes without a request and when the service stops, after a
  push. Opening it again takes a few milliseconds.

If a push fails, keep the changes, report `unsent` in every response, and try again at the next
request and every minute. Never delete this replica because a push failed.

Pull and push are both `collection.sync_collection(auth, sync_media=False)`. `NO_CHANGES` and
`NORMAL_SYNC` are success, as in `automation.py`. Reuse `_wait_for_new_timestamp` and
`_has_unsent_changes` from there by moving them to a shared module.

### When Anki asks for a full sync

`FULL_SYNC` and `FULL_DOWNLOAD` mean another client replaced the collection or changed its structure.

1. Read the unsent answers: rows in `revlog` with `usn = -1` and `ease` from 1 to 4, oldest first.
   Keep `id` (the time in milliseconds), `cid`, `ease` and `time`.
2. Close the collection and move the file to `previous.anki2`, replacing an older one.
3. Download with `full_upload_or_download(..., upload=False)` and reopen.
4. Replay each answer. Skip it if the card is gone or has a newer review. Otherwise call
   `collection._backend.get_scheduling_states(card_id)` and `sched.build_answer(...)`, set
   `answered_at_millis` and `milliseconds_taken` to the original values, and call
   `sched.answer_card(...)`. This was tested, also for cards that are not at the front of the queue.
5. Push, and return how many were replayed and skipped. The app shows a message if any were skipped.

`FULL_UPLOAD` means the server has no collection. Never upload. Show "No cards yet" with the steps
to sync from Anki first. A new account answers `FULL_SYNC` or `NO_CHANGES` with an empty collection;
treat it the same way.

### Undo

- The server keeps the ratings given since the last sync. Every study response contains
  `undo: {"rating": 3}` or `null`.
- To undo, call `collection.undo()` until an answer has been undone, stepping over `Select Deck`.
  Compare with the engine's own English label, so never set a language on this collection.
- Return the undone card, with its answer open. Stay in that card's deck.
- Undo reaches back to the last sync. After that, the button is disabled.

### The day

Anki decides what "today" is from the process's time zone, and the container runs in UTC. In Riga
the day would then start at 6:00 in winter and 7:00 in summer.

- Store one time zone in `runtime_state` under `timezone`.
- On its first visit the app sends the browser's zone from
  `Intl.DateTimeFormat().resolvedOptions().timeZone`. The server accepts only names that
  `zoneinfo.available_timezones()` contains.
- Apply it with `os.environ["TZ"]` and `time.tzset()` **before** a collection is opened. Changing it
  later has no effect on an open collection, so close and reopen all of them.
- If the browser's zone later differs, show "Your day starts at 4:00 in Riga. Use Lisbon instead?"
  Don't change it without asking, because that moves the day for every account.
- The engine reads the system's zone files in `/usr/share/zoneinfo`. The Python package `tzdata` doesn't help. The
  base image has to contain them, so add a container test that checks the start of the day in `Europe/Riga`.

## 5. Study

### Which card comes next

Anki studies one deck with its subdecks at a time, so "Start review" goes through the decks in order.

1. For one deck, call `decks.set_current(deck_id)`, then `sched.get_queued_cards(fetch_limit=1)`.
2. For all decks, take the top-level decks in `sched.deck_due_tree()` order and use the first whose
   queue has a card. Skip a deck that has a count but an empty queue.
3. If nothing is left now but a learning card is due later today, return `waiting` with its time.
   That is the lowest `due` among cards with `queue = 1`.
4. Otherwise return `finished`.

Call `set_current` only when the deck changes.

### Button times

Use `sched.describe_next_states(card.states)`. The strings contain the invisible characters U+2068
and U+2069 and short units, for example `<⁨10⁩m`. Remove those characters, then write `10m` as
"10 min", `8d` as "8 days", `1.2mo` as "1.2 months" and `<1m` as "Under 1 min".

### Answering

`POST /accounts/{id}/answers`

```json
{"answerId": "7f0c…", "cardId": 1700000000001, "rating": 3, "takenMs": 4200}
```

1. If `answerId` is one of the last 50, return the stored response. This makes a retry safe.
2. If `cardId` is not the card last handed out, return `409` with the current card. Don't call the
   engine, because a failed call clears the undo history.
3. Otherwise call `build_answer` with the states that were handed out, set `milliseconds_taken` to
   `takenMs` limited by `card.time_limit()`, and call `answer_card`.
4. Return the next card in the same response.

`rating` is 1 to 4 for Again, Hard, Good, Easy, the same as `ease` in `revlog`. Pydantic must reject anything
else. **The engine counts from 0**: `CardAnswer.AGAIN` is 0 and `CardAnswer.EASY` is 3. Convert in one place only.

In the browser, the pressed button shows for 380 ms as in the prototype, while the request runs. If it
fails, keep the card and the chosen button, say "Your answer isn't saved yet", and offer "Try again" with
the same `answerId`. Never move to the next card before the server has confirmed the answer.

## 6. Showing a card

The prototype shows a tidy front, back and example. Real cards are HTML made by a template. The server
turns each side into one of two kinds.

### Plain: drawn like the prototype

Use it when all of these hold:

- the note type's CSS is unchanged from Anki's default for its `originalStockKind`;
- the rendered sides contain only text and `br`, `div`, `p`, `b`, `strong`, `i`, `em`, `u`, `sub`,
  `sup`, `ul`, `ol`, `li`, `img`, `ruby`, `rt`, `rp`, and `span class="cloze"`;
- the answer contains `<hr id=answer>`, or the note type is cloze;
- there is no MathJax (`\(`, `\[`) and no `[[type:…]]`.

The part after `<hr id=answer>` is the back. Its first line is the large answer, and the other lines are
the smaller ones below it. So "memory", "きおく · kioku", "記憶に残る一日だった。" comes out as in the
prototype. For cloze, the same text stays in place and the hidden part is revealed in the accent colour.

The server returns HTML with those tags only. It drops every attribute except `src` on `img` and the
`cloze` class. Use `html.parser` from the standard library and an allow-list; don't use regular
expressions to remove tags.

Text sizes follow the prototype's `data-long` values: `sign` for up to 5 Japanese or Chinese characters,
then `word`, `words` and `text`. Set `lang` to `ja` if there is any kana, or to `zh` if there are only Han
characters. Otherwise leave it out.

### Framed: everything else

Show the card as Anki would, inside the same white card.

```html
<iframe sandbox="allow-same-origin" srcdoc="…" title="Card"></iframe>
```

- Use exactly this `sandbox` value. Without `allow-scripts`, no script or event handler in the card
  runs. Inline scripts and `onerror` were tested. `allow-same-origin` lets the app measure the height.
  **Never add `allow-scripts` next to `allow-same-origin`.**
- The document is `<base href="/api/study/accounts/{id}/media/">`, the note type's CSS, and
  `<body class="card">` with the side's HTML. In the dark theme, add `nightMode` and `night_mode`
  to the class, which is what Anki's own templates expect.
- Set the height from `scrollHeight`, and again when images have loaded. Long cards scroll inside the
  card, not the page.
- Links open nothing. Number keys and Space must still work after a click inside the frame, so return
  the focus to the app.
- Replace `[[type:…]]` with nothing.

### Audio and images

- `card.question_av_tags()` and `card.answer_av_tags()` give the sounds of each side. Return their
  addresses in order, and put a play button where `[anki:play:q:0]` stands. For a plain card, put the
  buttons below the text.
- Play automatically if `card.autoplay()` is true. If the browser blocks it, show the button only.
- Show text-to-speech tags as nothing in version 1.
- `GET /accounts/{id}/media/{name}` serves a file from `collection.media.dir()`. Accept a bare file name
  only: reject `/`, `\`, `..` and empty names, and check that the resolved path is inside the folder.
- Send the type from `media.py`, `nosniff`, `Cache-Control: private, max-age=86400`, and the policy
  `default-src 'none'; style-src 'unsafe-inline'; sandbox`. An SVG opened by itself then can't run
  scripts. Other file types are sent as a download. Support `Range`, which Safari needs for audio.
- Media syncs in the background with `collection.sync_media(auth)` after the first pull, and after later
  pulls. Reviews and collection syncs work meanwhile, and a download that was cut off resumes. Until a file is there, answer `404` and let the app show "Still downloading". The first sync
  copies all media of the account, so the hub then stores it up to three times. Show the progress on Today.

## 7. API

All paths are under `/api/study`. JSON uses camelCase, like `/api/v1`. Errors are
`{"detail": "…"}`, with the same status codes as `_run_automation`: 404, 409, 422 and 503.

| Method and path | Purpose |
| --- | --- |
| `GET /accounts` | Enabled sync accounts: `id`, `username`. And `timezone`, or `null` |
| `PUT /timezone` | `{"timezone": "Europe/Riga"}` |
| `GET /accounts/{id}/today` | Everything on Today |
| `GET /accounts/{id}/next?deck=` | The next card. Without `deck`, all decks |
| `POST /accounts/{id}/answers` | Answer and get the next card |
| `POST /accounts/{id}/undo` | Undo the last answer and get that card |
| `POST /accounts/{id}/sync` | Push now. The app calls it when the user leaves Study |
| `GET /accounts/{id}/session?since=` | End of the day: answers since a time, in order |
| `GET /accounts/{id}/decks/{deck}` | One deck |
| `GET /accounts/{id}/decks/{deck}/cards?search=&limit=&offset=` | Its cards, 50 at a time |
| `PUT /accounts/{id}/decks/{deck}/new-per-day` | `{"value": 8}`, 0 to 9999 |
| `GET /accounts/{id}/duplicate?front=` | The deck that already has this front, or `null` |
| `POST /accounts/{id}/notes` | Add |
| `GET`, `PATCH /accounts/{id}/notes/{note}` | Read and edit the fields |
| `DELETE /accounts/{id}/notes/{note}` | Undo an addition |
| `GET /accounts/{id}/slipping` | The cards to fix |
| `POST /accounts/{id}/slipping/{card}` | `{"action": "set-aside" \| "bring-back" \| "leave" \| "undo-leave"}` |
| `GET /accounts/{id}/progress` | Everything on Progress |
| `GET /accounts/{id}/media/{name}` | One file |

An account that doesn't exist or is switched off is a `404`. Every collection response also has
`syncedAt`, `unsent` and, after a full sync, `skippedAnswers`.

`next`, `answers` and `undo` return the same shape:

```json
{
  "state": "card",
  "card": {
    "id": 1700000000001, "noteId": 1700000000000, "deckId": 12, "deckName": "Japanese Core 2000",
    "kind": "plain", "lang": "ja", "size": "sign",
    "front": {"html": "記憶", "audio": []},
    "back": {"html": "memory", "details": ["きおく · kioku · noun"], "audio": []},
    "times": ["10 min", "3 days", "8 days", "21 days"],
    "slipping": false
  },
  "counts": {"review": 41, "learning": 7, "new": 12, "done": 24},
  "undo": {"rating": 3},
  "syncedAt": 1798854696, "unsent": 24
}
```

With `"state": "waiting"`, `card` is missing and `nextAt` is set. With `"state": "finished"`, both are
missing. A framed card has `"kind": "frame"` with `css` and the HTML of both sides.

### Where each number comes from

Anki's days start at 4:00, so use `sched.day_cutoff` for every day calculation and never midnight.
"This month" means the last 30 such days. Only count `revlog` rows with `ease > 0`. This leaves out
manual changes.

| On screen | How to get it |
| --- | --- |
| Cards today, per deck and in total | `sched.deck_due_tree()`, top-level decks. They respect the daily limits |
| Done today | Different cards answered since the day started, minus those still due today |
| About 11 minutes | Cards left × the average time per card and day over the last 30 days. 8 seconds per card if there is no history |
| Next 30 days | `_backend.graphs(search="", days=31).future_due`. Reviews only. Today's bar is the number left today |
| Remembered this month | `true_retention.month` of the same call: passed ÷ (passed + failed), young and mature together |
| Days in a row | Days with at least one answer, back from today, or from yesterday if there is none today |
| Cards you know well | Cards with `ivl >= 21`, not suspended |
| Joined this month | Different cards with a row in the last 30 days where `ivl >= 21` and `lastIvl < 21` |
| Not started, growing, known well | `type = 0`; `ivl < 21`; `ivl >= 21`. Without suspended cards |
| How long you remember | `ivl` in six groups: 1 day, up to 1 week, 3 weeks, 2 months, 6 months, more |
| Remembered, per deck | The same retention with `deck:"…"`. Hide decks with fewer than 20 reviews |
| Target | The deck preset's `desiredRetention`, only if the `fsrs` setting is on. Otherwise no target line |
| Remembered first time | Of the cards answered in the session, those whose first answer was not Again |

`_backend` methods are not a public interface. Keep every use of them in `study.py`, and cover each with a
test, so that an update of `anki` fails in CI and not in use.

If a number can't be computed yet, the app leaves it out. It never shows 0% for "no reviews".

### Adding

- **One way** uses the note type with `originalStockKind` 1 and **Both ways** the one with 2. Never look them
  up by name: in a French collection they are called "Basique", with the fields "Recto" and "Verso". If one is
  missing or doesn't have exactly two fields, disable that choice and say why.
- The fields take plain text. Escape it, and turn line breaks into `<br>`. The example goes on a new line of
  the back.
- The duplicate warning uses `note.fields_check()`. It warns and doesn't block.
- "Undo" deletes the note. Allow it only for notes this app added since the service started, and only while
  none of their cards has been reviewed.

### Editing

- Show every field of the note, with its own name as the label. Basic notes have two, as in the prototype.
- If a field contains only text, `br` and `div`, edit it as plain text. Otherwise edit its HTML in a monospace
  box with the note "This field has formatting." Never strip formatting by saving.
- Save with `collection.update_note`. Send `mod` from the read back with the change, and answer `409` if the note
  has changed since.

### Slipping

A card is on the list if one of these is true:

- it has been forgotten five times or more and still isn't known:
  `prop:lapses>=5 prop:ivl<21 -is:suspended`;
- Anki has suspended it as a leech: `tag:leech is:suspended`. Show "Paused by Anki" and offer "Bring back".

What the buttons do:

| Button | Effect |
| --- | --- |
| Save card | Edits the note, then hides the card from the list as below |
| Set it aside | `suspend_cards`, and removes the `leech` tag so it leaves the list |
| Bring back | `unsuspend_cards`, and removes the `leech` tag |
| Leave it as it is | Hides the card until it is forgotten again |

"Hides" means a row in a new table, `study_left_alone(sync_user_id, card_id, lapses)`. The card comes back
when its `lapses` is higher than in the row. Create the table in migration 4.

"Sorted out" lists what was done during this visit, each with its undo.

### New cards a day

Set `deck["newLimit"]` and save with `decks.update_dict`. This is Anki's "This deck" limit. It
leaves other decks with the same preset alone and doesn't cause a full sync. Never change the preset. Show the
deck's own limit if it has one, otherwise the preset's `new.perDay`.

## 8. Where the app differs from the prototype

These are decisions, not mistakes.

| Prototype | App | Why |
| --- | --- | --- |
| The name "anki" in the header | "Study", from one constant | Anki is a trademark, and the name is still open |
| Cards from all decks are mixed | One deck after another | Anki has one queue per deck |
| A Hint field on every card | Only if the note type has a field named "Hint" | Adding a field forces a full sync on every device |
| Undo is always possible | Back to the last sync | Syncing clears Anki's undo history |
| Undo still works after editing a card | It is disabled | Edits are synced at once |
| "Synced 2 min ago" is fixed text | The real time. "3 answers not sent yet" if there are any | |
| "Tomorrow: 61 cards" | "Tomorrow: 61 reviews" | The forecast doesn't include new cards |
| Five flat decks | Top-level decks. Subdecks are listed inside a deck | Real collections are nested |
| The dialog is drawn by hand | Omakase's `Dialog` | It already handles focus and Escape |

## 9. States the prototype doesn't show

Use Omakase's `Empty` and `Message` parts and its rules for words: plain, short, and with a way out.

| State | What the user sees |
| --- | --- |
| First load | Skeleton in the shape of the page after 300 ms. Nothing before that |
| Session has ended | The hub's sign-in page, then back to the same address. An unsent answer is offered again |
| No sync account | "Create an account for Anki first", with a link to the admin page |
| Several accounts | A choice on the first visit, remembered, and changeable in the header |
| The account has no cards | "No cards yet. Sync from Anki once, and they appear here", with the steps |
| First download | "Getting your cards". Later "Getting your images and sounds", with a count |
| Nothing due today | "Nothing to review today", and when the next cards come |
| Learning cards come back later | "3 cards come back in 12 minutes", with "Back to today". It goes on by itself |
| The sync service is down | A notice. Studying goes on, and answers are kept |
| The hub can't be reached | "No connection to the hub", with "Try again". The screen stays as it is |
| The card changed elsewhere (`409`) | The next card, and "This card was already answered on another device" |
| Answers skipped after a full sync | "2 answers could not be kept, because their cards changed elsewhere" |
| Not enough history | The number is left out, with a sentence instead |
| A deck with no cards | "This deck is empty", with "Add a card" |
| Nothing is slipping | The prototype's text. Open the Slipping screen and set both cards aside to see it |

## 10. Look, keyboard and access

- **Match the prototype** at 1280×832 and 390×844, in light and dark. The pictures in
  `design/study-app/screens` are the reference. Differences from section 8 and real data are fine.
- Omakase's check reports about 40 hand-set radii and letter spacings in `app.css`, and one fixed colour. The
  sizes are part of this design: keep them, with `omakase-ignore: study design` on those lines. Replace the
  colour `#0c160a` by using Omakase's dialog.
- The prototype uses Noto Sans JP if it is installed. Don't load a font from another host. Use the system's
  Japanese fonts, in this order: Hiragino Sans, Noto Sans JP, Noto Sans CJK JP, Yu Gothic.
- **Keys:** Space or Enter shows the answer. 1 to 4 answer. After the answer opens, the focus is on Good. On Today,
  Space starts. In Add, Enter goes from Front to Back and then adds, Shift Enter makes a new line, and an
  Enter that finishes Japanese input does nothing. Number keys do nothing while the user is typing.
- Everything works without a mouse and with a visible focus. Touch targets are at least 44 px.
- Colour never stands alone: the four answers also have a drawing, a word and a time.
- With reduced motion, nothing moves.
- Nothing scrolls sideways at 320 px, and a very long word breaks.
- The page has a web app manifest and icons, so it can be added to a phone's home screen and opens at `/study`.

## 11. Tasks

Tasks 1 to 5 give an app you can use every day. Each later task can ship by itself.

### 1. Foundation

`study_dir`, migration 4, the internal key, `/api/study` forwarding, the `/study` page and its policy,
`GET /accounts`, and a "Study" link in the admin page's top bar.

Done when:
- `/study` shows an empty page in Grove after sign-in, and `/api/study/accounts` needs the session;
- `/internal/study` refuses a missing key, a wrong key and an access token;
- `/`, `/api/v1` and `/mcp` answer as before.

### 2. Collection, sync and time zone

`StudyService` with the rules in section 4, but without undo and replay.

Done when:
- the first pull downloads the collection, and no code path can upload one;
- an unsent answer survives a stopped sync service and a restart, and arrives later;
- with the time zone Europe/Riga, the day starts at 4:00 there, in summer and winter.

### 3. Study API

`next`, `answers`, `undo` and `sync`, and the replay after a full sync.

Done when:
- a second real client receives every review, with the right rating and time;
- sending an answer twice counts once, and a wrong card changes nothing and keeps undo;
- undo works across two decks, and is `null` after a sync;
- after a field is added on another client, unsent answers are replayed and the skipped ones counted.

### 4. Cards and media

`study_cards.py`, the media route and the background media sync.

Done when:
- Basic, reversed and cloze cards come out as plain, and a card with its own CSS as framed;
- a card full of script tags, event handlers and `javascript:` links runs nothing, tested in a browser;
- a French collection works;
- `..%2f`, an absolute path and a link out of the folder are refused.

### 5. Study and Today screens

The app shell, routes, themes, both screens, and the states in section 9 that belong to them.

Done when:
- a full review works with the keyboard only, and on a phone;
- cutting the connection in the middle of an answer loses nothing and counts nothing twice;
- both screens match the pictures.

### 6. End of the day

Done when it shows the real session with its plants, the forgotten cards and the next deck. With 300 cards it
stays readable on a phone.

### 7. Decks and editing

Done when subdecks, the search, the pages of cards, the edit dialog and the new-card limit work on a deck with
10,000 cards, and a search for `"x" :y*` finds that text instead of failing. Build queries with
`collection.build_search_string` and `SearchNode`, never by joining strings.

### 8. Add

Done when one way, both ways, the duplicate warning and undo work, and the card shows up on a second client.

### 9. Slipping and Progress

Done when every number matches Anki Desktop's statistics for the same collection, and a card that was left alone
comes back after it is forgotten again.

### 10. Finish

MathJax from vendored files for framed and plain cards, home-screen icons, the README, the Umbrel description and
release notes, and the version number.

Done when `docs/EXECUTION_PLAN.md` lists the study app, and the app has been used for a week on the Umbrel
without losing a review.

## 12. Tests

- Follow the existing style. `tests/test_sync_integration.py` starts a real sync server when
  `RUN_NETWORK_TESTS=1` is set. Every rule in section 4 needs a test there, with two clients. Mocks don't count for
  these.
- CI doesn't set that variable today. Add a job that does, since these tests protect people's reviews.
- Add browser tests with Playwright in a CI job of their own: one full review by keyboard, a lost connection, the
  hostile card, and each screen at both sizes in both themes without errors or sideways scrolling.
- Add a test that fails if the code contains `upload=True` in any `study*.py` file.
- `ruff format --check .`, `ruff check .` and `pytest -q` pass, as in `ci.yml`.

## 13. What the reviewer checks

The reviewer is not the agent who wrote the code. Start from the running app and the rules in section 2, not from
the tests in the pull request, and write at least one test of your own for tasks 2, 3 and 4.

1. **Lost answers.** Stop each service during a review: the sync service, the mcp service, the web service. Count the
   reviews in the collection before and after.
2. **Double answers.** Send the same request twice at the same time. Press 3 twice fast.
3. **Two clients.** Review the same card in Anki Desktop and in the app, then sync both.
4. **Full sync.** Add a field in Anki Desktop while the app has unsent answers.
5. **Uploads.** Look for any way to send a whole collection. There must be none.
6. **Hostile cards.** Try to run a script from a card, from its CSS, from an SVG and from a file name.
7. **Access.** Call every new route without a session, from another origin, and port 8082 directly.
8. **Existing clients.** Add a note over MCP in the middle of a review.
9. **Numbers.** Compare Today and Progress with Anki Desktop, near 4:00 as well.
10. **Shortcuts taken.** Look for tests that only check mocks, caught exceptions that hide a failure, sample data left
    from the prototype, and numbers that are fixed in the code.

## 14. Questions for the owner

Build with the default until the owner answers.

| Question | Default |
| --- | --- |
| What is the app called? | "Study" |
| How long does a sign-in last? It is 12 hours today, so a daily user signs in every day. A longer one also applies to the admin page | 12 hours, as today |
| Which page opens from Umbrel? | The admin page, with a link to Study |
| Is a third copy of the media fine on your disk? | Yes |
| From how many lapses is a card slipping? Anki itself uses 8 | 5, as in the prototype |

## 15. Later

Not part of this work. They are here so that version 1 doesn't block them.

- **1.1, more card types:** type the answer, text to speech, image occlusion, LaTeX.
- **1.2, in the pocket:** reviews without a connection, with a queue of answers on the phone. This needs HTTPS, for
  example from Tailscale. `answerId` and replaying answers already prepare for it.
- **1.3, a helping agent:** suggestions for slipping cards, such as a shorter answer, a hint or two cards instead of
  one. The owner accepts each one.
- **1.4, from anywhere into a deck:** share a page or a sentence to Add, and check cards that agents made over MCP
  before they enter a deck.
- **2.0, for the family:** a sign-in per person, each with their own account.
- **2.x, a product of its own:** the interface only talks to `/api/study`, so it can move to its own repository and
  name.
