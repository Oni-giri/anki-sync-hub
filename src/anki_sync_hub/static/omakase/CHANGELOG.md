# Changelog

Every release of Omakase, newest first. Versions follow [semantic versioning](https://semver.org).

**For agents updating an app:** read every entry newer than the version in the app's `omakase/VERSION`, oldest first, and apply its **Upgrade steps**. Then run `node omakase/scripts/check.mjs src` and look at the app in light and dark. An app on 0.x does not move to 1.0 in an ordinary update, see [`docs/upgrade-1.0.md`](docs/upgrade-1.0.md).

## [1.0.2] — 2027-01-02

Fixes from an independent review of 1.0.1.

### Added
- A licence: Apache 2.0, with the notices for Lucide and Geist in `THIRD-PARTY-NOTICES.md`. The installer copies both.
- `om-site-menu`, the menu button of a public page. On phones and small tablets the links open under the bar, without a script.
- `docs/icons.md` lists every icon name.
- In a chart, `null` leaves a gap, and an empty list says "No data yet."
- The browsers it needs are in the readme. Older Safari and Firefox no longer lose the workspace and website styles.

### Fixed
- `SiteNav`: on a phone the button no longer leaves the screen, and without links it stays on the right. The bar is solid, so the page no longer shows through it.
- Tables, boards, filters and `om-toast` look right on any page, not only inside `om-workspace`.
- Full pages no longer show the browser's 8px margin.
- Long words in large titles break with a hyphen, when the page has a `lang`.
- On a phone, a `Metric` without a chart keeps its note, and its figure stands at the end of the line.
- Nothing scrolls sideways at 320px. Every part is now tested at that width too.
- Printed pages keep their bars and marks.
- Charts: an infinite value no longer freezes the page. A value below zero keeps its real figure in the words, and `chart.note` says it is drawn at zero. Every label is escaped. A chart made before it is on the page takes the right style.
- `Omakase.theme()`: a new choice ends an earlier `auto`, and an unknown mode is an error.
- `js/omakase.js` loads on a server. Icons work there.
- The style check fails when it had nothing to read. It now also finds `rgb()` and named colours, corners, shadows and fonts set by hand, and icons and charts that do not exist. Ids, addresses and storage keys that start with `om-` are left alone.
- The installer never replaces a folder that holds anything but Omakase, and keeps the old copy until the new one is ready.

### Changed
- `--font-sans` and `--font-mono` are now `--om-font-sans` and `--om-font-mono`, so they no longer change the font of the page around Omakase. In the Tailwind files, the families are `om-sans` and `om-mono`.

### Upgrade steps
1. In `SiteNav`, give `om-site-links` an `id` and `popover`, and add the `om-site-menu` button at the end of the bar, as in `docs/components/SiteNav.md`. Without it the links stay in the bar.
2. If your own CSS uses `var(--font-sans)` or `var(--font-mono)` from Omakase, use `var(--om-font)` or `var(--om-mono)`. With Tailwind, replace `font-sans` by `font-om-sans` and `font-mono` by `font-om-mono` where you want Omakase's fonts outside `om-app`.
3. With Tailwind v4, import the style sheet in a layer: `@import "./omakase/css/omakase.css" layer(components);`. Utilities then win over parts, so look at the places where you use both.
4. Run the style check again. It is stricter, so it can find things it missed before.

## [1.0.1] — 2027-01-01

### Changed
- `Hero`, `SiteNav` and the product picture under them have a new layout. The bar runs across the page instead of floating in a capsule, the title stands on the left with the sentence and button beside it, and the product runs off the right edge.
- In Atlas, the opening lines up with the rest of the page again.

### Added
- `examples/landings/cut-paper.html`, an opening drawn for Grove.
- A new readme, with pictures made by `npm run pictures`.

### Removed
- `om-hero-art`, the small drawing above the title.

### Upgrade steps
1. Remove any `<svg class="om-hero-art">`. Nothing replaces it. The rest of the markup stays the same.

## [1.0.0] — 2027-01-01

A new design under the same name. It replaces everything in 0.x.

### Added
- Four styles, Studio, Signal, Grove and Atlas, each in light and dark. The markup is the same in all of them.
- Parts that were missing: charts that stay readable with a long list, conversation parts for assistants, and public pages.
- `js/omakase.js` for icons, charts and following the system setting. It has no dependencies.
- The style check names classes, variables, tones and themes that do not exist.
- `npm run verify` opens every part in all eight themes, on a desktop and on a phone, and checks accessibility.
- `examples/index.html` shows every part in any theme.

### Changed
- Every variable starts with `--om-`, so the system can live beside other styles.
- The font is Geist, in the repo, instead of Inter and JetBrains Mono.
- Releases from 1.0 on are tagged without a leading `v`. Installers already copied into apps look for `v` tags, so those apps stay on 0.x until someone moves them.

### Removed
- The 0.x React components. New ones come in 1.1; until then a React app uses the same markup with `className`.
- The corner blooms, the glass, and the parts listed at the end of the table in `docs/upgrade-1.0.md`.

### Upgrade steps
1. Only when the person asks for it: follow `docs/upgrade-1.0.md`.

## [0.4.0] — 2026-12-28

Everything you see now has one reason. Until this release the spacing tokens existed but no component used them, so 24 different paddings and 14 different gaps had crept in, five text sizes sat between 12 and 14px, and one arrow stood for three different states. The rules are in docs/principles.md.

### Added
- `docs/audit.md`: a prompt that verifies a finished UI. It measures the rendered screens, says what to fix, and asks before any typography or icon change.
- Role tokens: `text-s`, `text-m`, `text-l` and their line heights, `space-inset`, `space-page`, `size-control`, `size-control-sm`, `size-row`, and `space-8`. `om-comfy` now only changes these, instead of restyling each component.
- `ListGroup`, `ListRow` and `Steps` (`om-group`, `om-row`, `om-steps`), and `om-rail-t`, `om-id`, `om-end`, `om-cut`.
- Status glyphs `ask` (a question mark, `om-st-ask`) and `failed` (a cross, `om-st-fail`).
- Icons `IconUser` and `IconRun`.
- Pressed state on everything you can press, and one disabled look for all buttons.
- Style check rules `off-scale` (spacing between the steps) and `off-type` (text sizes and weights outside the scale).

### Changed
- **Spacing** steps are 4, 8, 12, 16, 24, 32 and 48: together 8, side by side 16, separate 24. One inset (16) for everything inside a card, and one 16px slot for every leading glyph, so text lines up between tabs, headings, rows and the sidebar.
- **Heights**: table rows are 44px (were 52), nav items, buttons, fields, switches and menu items 36, property rows 32. Comfortable: 56, 40, 36.
- **Borders** mean one thing each: `line` edge of a surface, `line-soft` between rows, `line-strong` around a control. Ghost buttons, `Segmented`, filter conditions and the search field now use `line-strong`. Run steps no longer have dashed dividers.
- **Radius**: 16, 12, 8, 6, 4, 3. `radius-lg` is now 8, `radius-sm` 6, `radius-xs` 4; menus and toasts use 12.
- **Type**: three sizes (12, 14, 20; comfortable 14, 16, 28) and two weights (400, 600) instead of seventeen sizes and three weights. JetBrains Mono is for real code only: issue numbers and agent names are set in Inter.
- **Status**: `returned` (an arrow) now only means sent back. A status takes the size and weight of its line.
- **Icons**: role icons are redrawn on the 16px grid with the same 1.5px line as the rest, in ink instead of pink, blue and teal. All icons are shown at 16px.
- **Types** (bug, feature…) are plain words, without a colour bar. Bars stay for who can see something and how severe it is.
- `Segmented` is white with an `accent-tint` selection instead of a grey strip, which the rules already forbade. Hover is `accent-wash` everywhere (nav items, ghost buttons and tables were grey).
- `HoldButton` shows its fill again while you hold it, and its label is no longer off-centre. A long value in a `Prop` row is cut instead of running out of the card.
- Old names (`space-1.5`, `space-2.5`, `om-text-body`, `role-author`, `label-bug`, `om-mk-*`…) still work and are marked as old.

### Upgrade steps
1. Reinstall, then run `node omakase/scripts/check.mjs src`.
2. Move each `off-scale` hit to the nearest step, asking: together (8), side by side (16) or separate (24)?
3. Replace each `off-type` hit with `var(--text-s)`, `var(--text-m)` or `var(--text-l)`, and 500 with 600 (something to find) or 400 (something to read).
4. Remove `om-mono` from agent names, and use `om-id` for issue numbers. Keep it for code, commits, branches and paths.
5. Where `returned` (`om-st-ret`) stood for something that failed, use `failed` (`om-st-fail`); where it stood for something waiting on the person, use `ask` (`om-st-ask`).
6. Replace custom coloured labels (`<Mark color shape>`, `om-mk-*`) with the plain word.
7. Icons with `size={14}` or `width="14"`: remove the size. Role icons pasted as SVG: paste the new ones.
8. If the app set its own height or padding on rows, tabs or buttons to make them line up, remove it. If a list has rows of two heights, move the second line to the detail page. In HTML, replace a rail heading's own styles with `om-rail-t`.
9. Run the audit in `omakase/docs/audit.md`.

## [0.3.0] — 2026-12-10

### Added
- **Self-hosted fonts**: Inter and JetBrains Mono ship in `fonts/` as variable WOFF2 files (latin and latin-ext, `font-display: swap`) with their OFL licences. `css/omakase.css` loads them from `../fonts/` instead of importing Google Fonts, so no page contacts a font service. Same font versions as before (Inter 4.001, JetBrains Mono 2.211); 184.5 KiB in all, an English page loads 86.6 KiB. Source and hashes: `fonts/README.md`.
- **Link component** for React: `OmakaseLinkProvider` and a `linkComponent` prop on `NavItem`, `Breadcrumb` and `StatusTabs`, so a router handles clicks without a page reload. Omakase still depends on no router. Also `useLinkComponent`, and the types `LinkProps` and `LinkComponent`.
- `StatusTabs`: an item with `href` is a real link (with `aria-current`); each item can take an `icon` instead of a status glyph.
- `Modal` and `CommandPalette`: focus moves in on open. Tab and Shift-Tab wrap round inside the dialog and otherwise move as the browser moves them (radio groups, shadow DOM, positive `tabindex`); each overlay has an invisible Tab guard (`data-om-focus-guard`) at each end for the wrap. Esc closes the topmost dialog, the one opened last, which also paints on top wherever it is in the page (nested dialogs close inner first). The page behind does not scroll and is `inert`, except toasts and anything marked `data-om-keep-active`, which stay usable as a whole, and live regions (`aria-live` other than `off`, `role="status"`, `role="alert"`), which are still announced while the controls in them are inert. An `inert` the app sets itself is left alone, and one it clears while a dialog is open is worked out again. An inert the app clears is set again; app code that clears it again at once (a focus manager fighting it, say) is left in charge, so the two cannot loop. A dialog that is hidden (a Suspense fallback, a media query or stylesheet, `hidden="until-found"`, a closed `<details>`, `content-visibility: hidden`) lets the page go until it shows again, and then takes focus back; the last two are noticed at the next key or pointer press. A dialog taken out of the page and put back works again; focus the app moves behind an open dialog comes back into it. This also works for an app mounted in an open shadow root, with iframes in the dialog, in browsers without `checkVisibility`, and with two copies of Omakase on one page: they share one stack through `globalThis[Symbol.for('omakase.dialogs.v1')]`, a key that never changes and whose state only ever gains optional fields, so copies from different releases work together. Raise every dialog with the CSS variable `--om-overlay-z` (default 40); each open dialog adds its depth to it, and toasts stay 1000 above it. An `autofocus` field in the dialog gets focus on open. Known limits: content in a closed shadow root is only seen as its host, a dialog slotted into a shadow tree leaves the rest of that tree usable, and Shift-Tab round to a cross-origin iframe that is the last control stops on the frame itself once. On close, focus returns to the element that opened it, also a roving `tabindex="-1"` item. If that element is gone, focus goes back along the chain (a Modal started from the command palette returns to what opened the palette), then to the nearest remaining ancestor that takes focus, a menu trigger in it (`aria-expanded` or `aria-controls`), or the control just before the opener. A dialog opened while nothing had focus (from a timer, say) leaves focus on the page body when it closes. `Modal` takes `initialFocus`.
- `IconChevronDown` (`icons/chevron-down.svg`), the `om-select` wrapper and `Select`'s `wrapperClassName`.
- `Breadcrumb` takes a `label` for its `nav` (default "Breadcrumb"), and item labels can be any React node.
- Repo checks (dev-only, nothing for apps): `npm run verify` runs `build.mjs --check`, the style check, a type check, tests with React 19 in jsdom, and browser tests in headless Chromium (`npm run test:browser`, with `playwright-core`; run `npx playwright-core install chromium` once).

### Changed
- **React 19 is required** (peer dependency `react >= 19`): `Input`, `Select`, `Textarea`, `Button` and `BulkAction` take `ref` as a plain prop instead of `forwardRef`, and so does `NavItem` (new).
- Selects draw their own chevron 12px from the right edge, with the text ending before it, instead of the browser arrow pinned to the border (the fix Act-CI made in its #10). The select sits in an `om-select` wrapper (an inline-grid `span`, full width by default) that is its box: **size and place the wrapper, not the select**. `Select` now renders `<span class="om-select">` around the `<select>` (code or tests that expected the select as a direct child should look inside the wrapper); `ref` and `className` still reach the select. It moves sizing and placement from `style` (width, min and max width, flex, grid placement, margin, position) and `display: none` to the wrapper, and `hidden` hides the wrapper too. In right-to-left text the arrow is on the left.
- `StatusTabs` without `href`s are buttons in a labelled group, the selected one with `aria-current="true"`, instead of `role="tab"` buttons in a tablist: the strip filters a list and has no tab panel, and it is one choice of several rather than a set of toggles. Every button is in the Tab order and arrow keys are left to the page. A strip can mix links and buttons.
- `Segmented` is a radio group: only the selected option is in the Tab order, and the arrow keys **change the selection** (calling `onChange`), as radio buttons do.
- Esc for `Modal` is now heard on `document` instead of `window`, and is ignored when another handler already called `preventDefault()` (so a field inside can use Esc itself).
- `Input`, `Select` and `Textarea` keep their `displayName`.
- Accessibility: `Field` links its hint or error to the control; `Switch` is described by its description; `CommandPalette` is a combobox with an active option; the unread dot is announced; `Modal` is labelled by its title.
- `CommandPalette` options are no longer Tab stops: the arrow keys move the active option and focus stays in the input. Its Esc is handled with the Modal's (on `document`).
- `CodeBlock`'s Copy button is no longer a live region; "Copied" is announced from a hidden status element next to it.
- `HoldButton` stops filling when the pointer is cancelled (a touch turns into a scroll) or the button loses focus.
- A scrim click closes a modal only when the press starts on the scrim (dragging a text selection out no longer closes it). Tall modals scroll inside the overlay.
- `Breadcrumb` items without `href` render as text instead of an `<a>` without a link.

### Upgrade steps
1. Reinstall. If the app copies the CSS some other way, copy `fonts/` next to `css/` too (the CSS loads `../fonts/<file>`), and keep the licence files.
2. Remove any Google Fonts `<link>` or `@import` for Inter or JetBrains Mono, and any Content-Security-Policy exception for `fonts.googleapis.com` or `fonts.gstatic.com`.
3. React apps must use React 19. A React 18 app stays on 0.2.1 until it upgrades React.
4. React apps with a router: wrap the app in `<OmakaseLinkProvider component={RouterLink}>`, with an adapter defined outside any component (AGENTS.md section 1). Then use `href`s on `NavItem`, `Breadcrumb` and, when the filter is in the URL, `StatusTabs` items.
5. HTML pages: wrap each single select in `<span class="om-select">` and add the chevron icon after it (docs/components.md, Field). Move any `width`, `min-width`, `flex` or `grid-column` from the select to the wrapper. React apps: nothing to do for `style`; move sizing classes from `className` to `wrapperClassName`.
6. HTML status strips that filter a list: replace `role="tablist"` with `role="group" aria-label="…"`, and `role="tab" aria-selected="true"` with `aria-current="true"` on the selected button (drop `aria-selected` from the others; see `examples/app.html`).
7. If the app handles Esc itself for something shown over a `Modal`, do it on that element or on `document` in the capture phase, and call `preventDefault()` there: Omakase's listener runs on `document` and skips handled events. A listener on `window` runs too late.
8. Remove app code that did a dialog's job around `Modal` (its own Esc listener, scroll lock or focus restore), so it does not run twice. Content portalled outside a dialog (a date picker in `document.body`, for example) is inert while the dialog is open: render pop-ups inside the dialog, or mark an element that must stay usable behind dialogs (an app's own toast region, say) with `data-om-keep-active`. Omakase's `Toast` stays usable on its own. If the app sets `z-index` on `.om-overlay`, set `--om-overlay-z` instead, so a dialog opened from another still paints on top.

## [0.2.1] — 2026-11-27

### Changed
- Dark theme is now **graphite**: a neutral near-black with no colour cast (`canvas` #0F1012, cards #18191C), replacing the navy of 0.2.0. Blooms are fainter in dark. Light theme unchanged.

### Upgrade steps
- None in app code: reinstall to get the new `tokens.css` / `omakase.css`.
- If the app copied any dark colour value instead of using `var(--token)`, replace it with the token.

## [0.2.0] — 2026-11-27

### Added
- **Dark theme**: `data-theme="dark"` forces it, `data-theme="auto"` follows the OS. React: `<AppRoot theme="dark" | "auto">`.
- **Comfortable density** for public and consumer pages: `om-comfy` next to `om-app`, or `<AppRoot density="comfortable">` (15px text, 60px rows).
- **Label shapes**: marks differ by shape as well as colour (`om-mk-split`, `om-mk-dots`, `om-mk-hollow`, `om-mk-short`; `<Mark shape="…">`). Built-in labels have one automatically. Max 8 label kinds per app.
- **Inline icons** that follow the text colour: `react/icons.tsx` (`IconIssues`, `IconSearch`, …), class `om-ic`.
- Catalogue pieces: `TopBar`, `Container`, `Tile`, `CodeBlock`, `Sparkline`, `SearchField`, `om-prose`, `om-card-link`.
- Tokens: `surface-hover`, `surface-inset`, `glass-strong`, `glass-line`, `alert`, `scrim`.
- Style check rule `icon-img`; example `examples/brewhunt.html`; `docs/field-tests.md`.

### Changed
- Every colour in the components now comes from a token (needed for dark).
- Ratio bar segments are separated by a 1px gap.
- `AppRoot` takes `theme` and `density` props.

### Upgrade steps
1. Replace every icon used as `<img src="…/icons/x.svg">` with the matching `Icon…` component (React) or the inline SVG with `class="om-ic"` (HTML). The style check flags them as `icon-img`.
2. Replace any hard-coded copies of these old values with tokens: `#E4E4E9` → `var(--line)`, `#F4F4F6` → `var(--surface-hover)`, `#63636E` / `#71717A` → `var(--ink-subtle)`, `#E11D48` → `var(--alert)`, `rgba(24,24,27,.38)` → `var(--scrim)`.
3. Custom labels: give each a `shape` so no two labels differ by colour alone; if the app has more than 8 label kinds, show the rest as plain text.
4. Public or consumer-facing pages: switch to comfortable density. Tools used all day stay dense.
5. Only if the app should offer dark mode: set `data-theme="auto"` on `<html>` (or a user setting), then check every screen in dark.

## [0.1.0] — 2026-11-26

First release.

### Added
- Tokens (`tokens.json`, CSS variables, Tailwind v3 preset and v4 theme), `css/omakase.css`, about 40 React components.
- `AGENTS.md` rules and checklist, component catalogue, page patterns, list and detail examples.
- Drop-in agent skill (`skill/omakase/`), installer and style check (`scripts/check.mjs`).
- Floating bars (toasts, bulk actions) are white; the system has no dark surfaces in the light theme.
