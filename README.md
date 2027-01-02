# Anki Sync Hub

<img src="assets/icon.svg" alt="Anki Sync Hub icon" width="96">

Anki Sync Hub is a self-hosted control plane for Anki's official sync server.
It is designed for a one-click Umbrel installation on a trusted local network
or a private Tailscale network.

The project is under active development. The first milestone provides:

- automatic Umbrel administrator provisioning and browser-based sync-user management;
- Anki's official, version-matched sync implementation;
- a same-origin gateway for `/sync/*` and `/msync/*`;
- basic health, storage, and request metrics;
- persistent configuration and collection storage;
- a bearer-token REST API for scripts and applications;
- an MCP endpoint whose deck operations use a separate headless Anki client.

No user-specific values are built into the image. On Umbrel, the platform's
generated app password provisions the `admin` owner on first start and appears
in Umbrel's standard credentials dialog. Portable Docker installs retain the
browser-based owner setup. Sync credentials and MCP tokens are managed in the
browser and stored in the mounted data directory. The same scoped token works
with both the REST API and MCP.

## Development status

See [docs/EXECUTION_PLAN.md](docs/EXECUTION_PLAN.md) for the staged execution
plan and acceptance criteria.

The current vertical slice includes owner onboarding, sync-account management,
live credential reload, a streaming sync gateway, request/storage metrics,
access-token management, REST endpoints, and MCP tools
to manage decks, notes, cards, and media.

## Local development

Python 3.12 or newer is required.

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/ruff check .
.venv/bin/pytest
```

The browser UI is plain HTML, CSS, and JavaScript in `src/anki_sync_hub/static`,
built with [Omakase](https://github.com/Oni-giri/omakase-design) in its Grove
style. Follow `static/omakase/AGENTS.md` when you change it, and never edit the
files in `static/omakase`. Check your changes with:

```bash
node src/anki_sync_hub/static/omakase/scripts/check.mjs src
```

Run the portable container stack with:

```bash
docker compose up --build
```

Then open `http://localhost:8080`. Create an owner and a sync account in the
browser. To provision the owner non-interactively, set both
`ANKI_HUB_ADMIN_USERNAME` and `ANKI_HUB_ADMIN_PASSWORD` on the `web` service.
Configure Anki's self-hosted sync server as
`http://localhost:8080/`.

For MCP, create a token in the UI and connect a Streamable HTTP client to
`http://localhost:8080/mcp` with this header:

```text
Authorization: Bearer ash_your_token
```

The same token can call the REST API at `http://localhost:8080/api/v1`:

```bash
curl http://localhost:8080/api/v1/decks \
  -H 'Authorization: Bearer ash_your_token'
```

Available endpoints:

- `GET /api/v1/decks`
- `POST /api/v1/decks` with `{"name":"Languages"}`
- `PATCH /api/v1/decks/{id}` with `{"name":"Languages::French"}` to rename or move a deck
- `DELETE /api/v1/decks/{id}?expected_cards=12`
- `GET /api/v1/notes?query=deck:Languages&limit=50&offset=0`
- `POST /api/v1/notes` with a deck, fields, optional note type, and tags
- `PATCH /api/v1/notes/{id}` with the `fields` to change, `tags`, or both
- `DELETE /api/v1/notes?id=1&id=2`
- `GET /api/v1/cards?query=deck:Languages&limit=50&offset=0`
- `PATCH /api/v1/cards` with `card_ids` and any of `deck`, `suspended`, and `flag`
- `DELETE /api/v1/cards?id=1&id=2`
- `POST /api/v1/media` with a multipart `file` field
- `GET /api/v1/openapi.json` for the machine-readable OpenAPI schema

Loopback integration tests start a real official sync server and are opt-in:

```bash
RUN_NETWORK_TESTS=1 .venv/bin/pytest tests/test_sync_integration.py tests/test_study_sync.py
```

To check that the day starts at 4:00 in the built image, in winter and in summer:

```bash
docker build --tag hub:test . && tests/container/run.sh hub:test
```

### Editing and deleting

Move three cards to another deck and suspend them in one request:

```bash
curl -X PATCH http://localhost:8080/api/v1/cards \
  -H 'Authorization: Bearer ash_your_token' \
  -H 'Content-Type: application/json' \
  -d '{"card_ids":[1700000000001,1700000000002,1700000000003],"deck":"Archive","suspended":true}'
```

Requests for several notes or cards accept up to 100 IDs. If one of them does
not exist, nothing is changed. A list of `tags` replaces all tags of the note.

Sync your devices before changing or deleting existing cards. Anki keeps one
version of a card when two clients changed it, usually the later one. For
example, suspending a card through the API can replace the progress of a review
that your phone has not synced yet, and deleting a deck also deletes a card that
your phone has moved elsewhere but not synced. This is how Anki merges changes
from any two clients. If a request fails with `409` or `503`, check the current
data before you retry it.

Deleting needs a token created with **Allow deletions**, which is off by
default and works without **Allow writes**. Deletions sync to every device and the hub cannot undo them, so keep
a backup from Anki.

- Deleting a deck also deletes its subdecks and all their cards. Pass the
  deck's `cardCount` from `GET /api/v1/decks` as `expected_cards`; if the
  number no longer matches, nothing is deleted.
- Deleting a note deletes all of its cards.
- Deleting a card also deletes its note if no other card uses it. Otherwise,
  editing the note later can create the card again, so suspend the card
  instead to remove only one side of a note.

### Images, audio, and video

Upload the file first, then put the returned `fieldText` in a note field:

```bash
curl http://localhost:8080/api/v1/media \
  -H 'Authorization: Bearer ash_your_token' \
  -F 'file=@cat.png'
# {"filename":"cat.png","fieldText":"<img src=\"cat.png\">","mimeType":"image/png","size":48213}
```

Audio and video return a `[sound:word.mp3]` tag instead, which Anki uses for both.

- Images: PNG, JPEG, GIF, WebP, AVIF, SVG, ICO
- Audio: MP3, M4A, AAC, OGG, Opus, Speex, FLAC, WAV
- Video: MP4, WebM, MKV, MOV, AVI, MPEG, OGV, 3GP, FLV

Files are stored as they are, and not every Anki client plays every format.
JPEG, PNG, MP3, and MP4 are the safest choices.

Files can be up to 50 MB, or 10 MB through the MCP tool `upload_media`, which
takes them as base64. The type is detected from the content, and the extension
is corrected if it does not match. If a different file already uses the name,
Anki stores the new one under another name, so always use the returned value.
Uploading the same file twice is harmless.

Files travel through Anki's media sync, so the automation client keeps its own
copy of the account's media. The first upload for an account downloads all of
its existing media and can take a while; it also uses that much extra storage.

## Security boundary

The application is intended for LAN or Tailscale access. The browser UI has
its own authentication and may additionally be protected by Umbrel's app
proxy. Sync, REST API, and MCP routes use application-level credentials because
native and programmatic clients cannot supply an Umbrel browser session.

Do not publish the HTTP service directly to the public internet. Put HTTPS,
Tailscale, or another authenticated private network in front of it.

When using Tailscale, connect through the Umbrel device's tailnet address or
MagicDNS name. Prefer Tailscale HTTPS when the client supports it. The app does
not need host networking or access to the Docker socket.

## Trademark

Anki is a registered trademark of Ankitects Pty Ltd. This project is not
affiliated with or endorsed by Ankitects.

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE).
