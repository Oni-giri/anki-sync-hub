# Omakase, instructions for coding agents

Omakase is a design system for tools people work in all day and the public pages that introduce them. There is one set of parts and four styles: Studio, Signal, Grove and Atlas, each in light and dark. "The chef chooses": the decisions are made, so apply them and do not redesign.

Read this file, then `docs/principles.md`. `docs/components.md` lists every part; each part has its own page with its markup and when to use it, and a working example in `examples/components/`.

## 1. Set it up once

| Stack | Do this |
| --- | --- |
| Any HTML | `<link rel="stylesheet" href="omakase/css/omakase.css">`, `<html data-theme="studio-light">`, `<body class="om-app">` |
| Vite, webpack, Astro | `import './omakase/css/omakase.css'` once, in the entry file. The bundler finds the fonts |
| React | The same stylesheet and the same markup, with `className`. Ready-made React components come in 1.1 |
| Tailwind v3 | Also `presets: [require('./omakase/tokens/tailwind.preset.cjs')]`. Where a part wins over a utility, write `!mt-8` |
| Tailwind v4 | `@import "tailwindcss"; @import "./omakase/css/omakase.css" layer(components); @import "./omakase/tokens/tailwind-v4.css";` The layer lets utilities such as `mt-8` and `hidden` win over a part |

- Keep `css/` and `fonts/` side by side. Never add a font link to another host.
- Load `js/omakase.js` only for icons, charts, or to follow the system's light or dark setting. It puts `Omakase` on `window`; its types are in `js/omakase.d.ts`.
- To follow the system without a flash of the other mode, load the script and call `Omakase.theme` in `<head>`, before the style sheet paints anything.
- On a server (Next, Astro), the script loads and `Omakase.icon()` works. Call `chart()` and `theme()` in the browser only, for example in `useEffect`.
- Charts set their sizes in `style` attributes. Under a strict content security policy, allow `style-src 'unsafe-inline'`, or the marks are drawn in the wrong size.
- It needs Chrome or Edge 120, Firefox 128, Safari 17.5, or newer.
- `css/omakase.css` is generated. Do not edit it in an app.

Then choose, and ask only if it is unclear:

- **Style.** Studio is the default, for internal tools. Signal is for dashboards, Grove for products clients see, Atlas for dense or technical work. One per product.
- **Mode.** `-light` or `-dark`. To follow the system: `Omakase.theme(document.documentElement, 'studio', 'auto')`.
- **Density.** `data-density="compact"` on the root for tools, `"comfortable"` for public pages and touch.

## 2. Build a screen

1. Find the parts in `docs/components.md`. Start a workspace from `examples/components/Workspace.html`, a public page from `Website.html`, an assistant from `Chat.html`.
2. Copy the markup from the part's page and keep its classes. Small helpers that have no page: `om-link` for a link in a text, `om-hint` for help under a field, `om-filters` around the filters above a list, and `om-sr-only` for words only a screen reader needs.
3. Write your own CSS for layout only, with tokens: `var(--om-gap)`, never `12px`; `var(--om-muted)`, never a colour code.
4. If a part is missing, build it from tokens, and say so at the end so it can be added here.

## 3. Rules that are easy to break

- One `om-primary` button per view. On a public page it is a `CallToAction`, and only there.
- Say what a colour means with `data-tone`: `blue` under way, `amber` waiting, `green` done, `red` late or broken, `purple` repeats, `neutral` no state. Never use a tone as decoration.
- Colour never speaks alone: a word or a figure stands beside it.
- Draw charts with `Omakase.chart()`, not another library and not by hand. Show `chart.note` when it has one.
- A value below zero is drawn at zero, and a missing one (`null`) leaves a gap. The words keep the real figure.
- Use `Omakase.icon()` for icons, with a name from `docs/icons.md`. No other icon family, no emoji.
- Set no corner, shadow, font or letter spacing by hand. Each style has its own.
- A part of a page in another mode, such as a dark section on a light page, needs both: `class="om-app" data-theme="studio-dark"`.
- Nothing loops, follows the pointer or scrolls by itself. A public page may have one still effect: `Ground` or `EdgeLight`.
- Only things that can be pressed have an edge or an arrow.
- Folio, its clients and its people are examples. Never ship them.

## 4. Words

Plain and short, in sentence case. Buttons name their result: "Create project", never "OK" or "Submit". An error says how to fix it. Empty pages say what goes there. No exclamation marks.

## 5. Before you finish

1. Run `node omakase/scripts/check.mjs src`, with the folder that holds your pages. It finds classes, variables, tones, themes, icons and charts that do not exist, hard-coded colours, corners, shadows and fonts, endless animation and emoji. If it says there was nothing to read, the folder is wrong. Fix every hit, or add `omakase-ignore` to the line and say why.
2. Look at the screen at 1280px and 390px, in light and in dark.
3. Go through it with the keyboard only.
4. Try it with an empty list, and with the longest list you expect.
5. For a new screen or a redesign, run `docs/audit.md`.
6. Say which rule you broke, if a request made you.

## 6. Updating an app

An installed copy keeps its version in `omakase/VERSION`. Run the installer again, then apply the **Upgrade steps** of every newer entry in `CHANGELOG.md`, oldest first.

**An app on 0.x is different.** 1.0 is another design with other markup, and 30 class names exist in both with different meanings. Never move an app to 1.0 as part of an ordinary update. Move it only when the person asks for it, with `docs/upgrade-1.0.md`.

## 7. Changing this repo

Edit `tokens/tokens.json`, `css/components.css`, `css/fonts.css` or `js/omakase.js`, then run `npm run build` and `npm run verify`. A new part needs its CSS, a page in `docs/components/` and an example in `examples/components/`, and it must work in all eight themes.
