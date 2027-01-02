# Principles

Omakase is a design system for tools people work in all day and the public pages that introduce them. It has one set of parts and four styles, each in light and dark.

## Start here

1. Load `css/omakase.css`. It holds the fonts, the tokens and every part. Add `js/omakase.js` if you need icons or charts. Every token in `tokens/tokens.json` is a CSS variable with the same name: `om-surface` is `--om-surface`.
2. Put `om-app` on the root and choose a style and mode in one attribute.

```html
<html data-theme="studio-light">
  <body class="om-app" data-density="compact">
```

3. Build from the components. Write your own CSS only for layout, and use tokens in it.

Themes are `studio`, `signal`, `grove` and `atlas`, each with `-light` or `-dark`. To follow the reader's setting, call `Omakase.theme(document.documentElement, 'studio', 'auto')`.

Everything is plain HTML and CSS. There is no framework to install, and it works inside React, Vue or a server template: copy the markup and keep the classes.

## Choose a style

| Style | Character | Choose it for |
| --- | --- | --- |
| Studio | Black on white, flat marks, hatching for what is open | The default. Internal tools and workspaces |
| Signal | Cool blue, tints with a bright edge | Dashboards and monitoring |
| Grove | Greens and one orange, gradients, round corners | Products clients see |
| Atlas | Ink, slate and ember, square slabs, mono figures | Dense, technical or editorial work |

Pick one per product and keep it. The markup never changes between styles, so a product can move later by changing one attribute.

## Colour

- Name the role, not the hue. `om-waiting` is amber in Studio, orange in Grove and ember in Atlas; it always means "waiting on someone".
- Pages sit on `om-surface`. `om-soft` marks a quieter region, `om-hover` the pointer, `om-selected` the choice.
- Text has three levels: `om-text`, `om-muted`, `om-subtle`. All three pass 4.5:1 on `om-surface`, `om-soft`, `om-hover` and `om-selected` in every theme.
- The `om-cta-*` colours belong to `CallToAction` and nothing else.
- `om-accent` belongs to the one primary action. Never use it for decoration or as a chart colour.
- Set a tone with `data-tone` and let the part pick its colours. Tone names are fixed words: `blue` under way, `amber` waiting, `green` done, `red` late or broken, `purple` repeats, `neutral` no state.
- Never let colour speak alone. Each status mark has its own shape, and a word or a figure stands beside it.

## Type

- One family, Omakase Geist (a renamed copy of Geist), in 400, 500, 600 and 700. Atlas sets figures, table heads and small labels in the mono stack.
- Page title `om-title`, card title `om-heading`, running text `om-body`, text people read rather than scan `om-read`, labels `om-label`, captions `om-meta`, one large figure per card `om-value`.
- Sentence case everywhere. Hierarchy comes from size and weight, never from capitals. Atlas is the one exception, for table heads and metric labels.
- Figures that line up use `om-num`.

## Space, corners and depth

- Three distances do most of the work: `om-gutter` from the edge of a page or pane, `om-pad` from the edge of a box, `om-gap` between neighbours. Between sections, `om-section-gap`. For the rest, `om-space-1` to `om-space-20` step by 4px.
- One edge per column. The title, the text and every box start on the same line. Pull borderless buttons out by `om-bleed`, so the icon meets the edge and not its empty padding.
- Lines have meanings: `om-line` separates, `om-edge` can be pressed, `om-field-line` can be typed in. Never swap them.
- What belongs together sits closer than what does not. `Space` has the measures.
- `data-density="compact"` for tools, `"comfortable"` for public pages and touch.
- Corners grow with the part: `om-radius-xs` for a checkbox, `om-radius-sm` for a button, `om-radius-lg` for a card, `om-radius-xl` for a dialog. Do not set a corner by hand; each style has its own. When a box holds a button near its corner, the outer corner is the inner one plus the space between.
- Separate with a hairline first, a quiet ground second, a shadow last. `om-shadow-lg` is only for things that float.
- Focus is a solid 2px outline in `om-focus`, at least 3:1 on every ground.

## Make it obvious

People should never have to work out what a thing is, or what it will do.

- **Look like what it does.** Only things that can be pressed have an edge or an arrow. Text that cannot be edited does not sit in a field.
- **Answer every action.** If a press cannot work yet, keep it and do it next. If it cannot work at all, say why beside it.
- **Keep what people made.** An edit adds a version; it never replaces one. If a step must replace something, say so first and offer Cancel.
- **Show your proof.** When an answer states a fact people may act on, name its `Source` beside it.
- **Stay still.** Never move what someone is reading.
- **Prefer Undo to a warning.** Do it at once, then keep the way back open for eight seconds. If it cannot be undone, such as an email, wait five seconds before it happens.
- **Do not offer what does nothing.** Leave out “New conversation” when one is already open and empty.
- **Say it once.** If the heading says it, the title bar does not have to.
- **Teach by showing.** What appears only under the pointer also shows on the selected item, and always on touch.

## Charts

Draw every chart with `Omakase.chart(element, type, data)`. It takes the style around it, and changes with it.

| Question | Chart |
| --- | --- |
| How much does each person have? | `load`, or `units` for four to eight people |
| How do these totals compare, and with last week? | `bars` |
| What is the whole made of? | `petals` for a page's main figure, `strip` for a small space |
| How far along is it? | `ring` for one, `progress` for several |
| Where is it heading? | `trend` |
| What level is it holding? | `steps`, or `weeks` against a limit |
| What happened each day? | `days` |

- A mark is one real thing for as long as it can be counted. Past that, one mark stands for 5, 10, 25 and so on, and `chart.note` says so. Show the note under the title.
- Marks people count sit in groups of five.
- What is still open stays in view: hatching, a track or an empty cell.
- The present is the strongest mark, and older readings step back.
- Do not add a second axis, a third dimension or a colour without a meaning.

## Icons

Use `Omakase.icon(name, size)`. They are Lucide icons, 173 of them, on a 24px grid with a 1.75 stroke: 16px in buttons, 17px in navigation, 18px on metric cards. Do not mix in another family. No emoji.

Omakase has no logo. The mark in the examples belongs to Folio, an invented product, so replace it with your own.

## Words

- Plain and short. Say what happened, then what to do: "No matching projects. Try another client, deliverable, lead or status."
- Buttons name their result: "Create project", "Clear filters", "Approve". Never "OK" or "Submit".
- An error tells people how to fix it: "Enter a project name."
- Speak to the reader as "you". Leave out "please", "oops" and exclamation marks.
- Folio, its clients and its people are examples. Do not ship them.

## Movement

- `--om-fast` for colour, `--om-base` for things that move, `--om-slow` for measures that grow. Ease with `--om-ease`; keep `--om-spring` for ticks and switches.
- Readings fade in and out; nothing flashes. An entrance plays once and nothing loops.
- With Reduce Motion on, every change is instant.

## Before you ship

- One primary action in each view. On a public page it is a `CallToAction`.
- A public page may have one effect, `Ground` or `EdgeLight`. Both stay still: nothing follows the pointer, scrolls by itself or arrives a word at a time.
- Every field has a visible label, and every icon-only button a name.
- The page works from the keyboard, at 390px wide, and in light and dark.
- Charts still read with the largest list you expect, not only the sample.
