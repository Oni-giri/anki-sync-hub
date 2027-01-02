# Study app design

The approved design of the study app, in Omakase's Grove style. What to build, and how the data works, is
in [`docs/STUDY_APP_SPEC.md`](../../docs/STUDY_APP_SPEC.md).

## Open it

Open `prototype/index.html` in a browser. It needs no server and no installation, only this repository,
because it uses the hub's own copy of Omakase.

Pick a screen and a theme in the address:

```text
prototype/index.html?screen=study&theme=dark
```

| `screen` | Shows |
| --- | --- |
| `today` | What is due, the decks, the next 30 days |
| `study` | A card with its answer open, part of the way through a review |
| `done` | End of the day |
| `decks` | The decks and one open deck |
| `add` | Adding a card |
| `slip` | Cards that are forgotten again and again |
| `slip-card` | The same, with one card open on a phone |
| `progress` | What is remembered |

Every control works. The shortest full review is Music theory, two cards. Below 640 px wide, the phone
layout appears.

## What is here

| Path | What it is |
| --- | --- |
| `prototype/index.html` | The markup of every screen, then the sample data and the behaviour |
| `prototype/app.css` | The app's own styles, with Omakase tokens. Start `study.css` from this file |
| `prototype/prototype.js` | Draws the markup in the browser. Don't ship it |
| `prototype/vendor/` | Preact, for `prototype.js` |
| `screens/` | Pictures of all 18 views: desktop at 1280×832, phone at 390×844 and twice the density |

## Port it, don't ship it

- The cards, decks, dates, times and numbers are invented. The button times come from a made-up formula. The
  spec says where each real value comes from.
- The markup uses a small template language: `{{ name }}`, `<sc-if>` and `<sc-for>`. The values come from
  `renderVals()` in the same file. Write them as components in the app.
- The focus handling, the keys and the delays in the code are part of the design. Keep them.
- The word "anki" in the header is a placeholder. The spec says what to use.
- `sprig` is the plant that stands for an answer: a seed for Again, a bent sprout for Hard, a seedling for
  Good, a plant for Easy. It belongs to this app and not to Omakase.
