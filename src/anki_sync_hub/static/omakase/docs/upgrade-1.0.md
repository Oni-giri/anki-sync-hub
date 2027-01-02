# Moving an app from 0.x to 1.0

1.0 is another design, not a new coat of paint. The prefix is still `om-`, but the markup, the tokens and the rules are new, and 30 class names exist in both with different markup. Move a whole app at once, on its own branch. Do not mix the two.

## Steps

1. Ask the person which style they want: Studio, Signal, Grove or Atlas. Show them `examples/index.html`.
2. Take a picture of every screen, to compare with later.
3. Run the installer with `OMAKASE_MOVE=yes`.
4. Set the root: `<html data-theme="studio-light">`, `<body class="om-app" data-density="compact">`. Remove `om-canvas` and `om-comfy`. `data-theme="light"`, `"dark"` and `"auto"` no longer exist.
5. Go through the app screen by screen with the tables below.
6. Run `node omakase/scripts/check.mjs src`. It names every class and variable that no longer exists. It cannot see the 30 shared names, so compare those with their new pages by hand.
7. Compare with the pictures, at 1280px and 390px, in light and dark.

## Parts

| 0.x | 1.0 |
| --- | --- |
| `om-btn om-btn-p` | `om-btn om-primary` |
| `om-btn-g`, `om-btn-d`, `om-btn-sm` | `om-ghost`, `om-danger`, `om-sm` |
| `om-btn-ok`, `HoldButton` (`om-hold`) | `om-btn om-primary`, with Undo in an `om-toast` |
| `om-st om-st-*` | `om-badge` with `data-tone`, see `Status` |
| `om-pri-*` | The plain word. Use `data-tone="red"` only when it is late or broken |
| `om-mark om-m-*`, `om-l-*` | The plain word |
| `om-ratio`, `om-tline` | `om-progress` or `om-distribution`, see `Meter`. With a title, a chart |
| `om-stat` | `om-metric`, see `Metric` |
| `om-spark` | `Omakase.chart(el, 'spark', …)` |
| `om-seg` | `om-segmented`, see `SegmentedControl` |
| `om-stab` | `om-tabs` for parts of one thing, `om-segmented` for a filter |
| `om-fld` | `om-field`, see `Field` |
| `om-overlay` and `om-modal` | The native `<dialog class="om-dialog">`, opened with `showModal()` |
| `om-toast` | Same name, new markup: `om-toast om-notice`, see `Message` |
| `om-alert` | `om-notice` with `data-tone`, or `om-error` under a field |
| `om-card-h`, `om-card-t`, `om-card-b` | `om-card` with `om-heading`, see `Card` |
| `om-nav` items | `om-nav-item` with `aria-current="page"`, see `Sidebar` |
| `om-crumbs` | `om-crumb`, see `Topbar` |
| `om-group` and `om-row` lists | `om-table`, or rows in an `om-card` |
| `om-empty` | Same name, new markup, see `Empty` |
| `om-tile` | Same name, new markup, see `Tile` |
| Icons from `icons/` or `react/icons.tsx` | `Omakase.icon('name', 16)` |
| `om-bulk`, `om-palette`, `om-menu`, `om-cond`, `om-code`, `om-prose`, `om-dock`, `om-skel`, `om-steps` | Not in 1.0 yet. Build from tokens, and say so |

## Variables

| 0.x | 1.0 |
| --- | --- |
| `--surface`, `--canvas` | `--om-surface`, `--om-bg` |
| `--surface-hover`, `--accent-wash` | `--om-hover` |
| `--accent-tint` | `--om-selected` |
| `--ink`, `--ink-2`, `--ink-muted`, `--ink-subtle` | `--om-text`, `--om-text`, `--om-muted`, `--om-subtle` |
| `--accent`, `--on-accent` | `--om-accent`, `--om-on-accent` |
| `--line`, `--line-soft` | `--om-line` |
| `--line-strong` | `--om-edge` around things to press, `--om-field-line` around things to type in |
| `--status-progress`, `--status-review`, `--status-done` | `--om-active`, `--om-waiting`, `--om-done` |
| `--text-s`, `--text-m`, `--text-l` | `om-meta`, `om-body`, `om-title` as classes |
| `--space-2`, `--space-3`, `--space-4`, `--space-6` | `--om-space-2`, `--om-space-3`, `--om-space-4`, `--om-space-6`, or `--om-gap` and `--om-pad` by role |
| `--radius-*`, `--shadow-card`, `--shadow-menu`, `--shadow-modal` | `--om-radius-*`, `--om-shadow-sm`, `--om-shadow-lg`, `--om-shadow-lg` |

## Staying on 0.x

An app can stay. Copies of the old installer only look for tags that start with `v`, and 1.0 and later are tagged without it, so they never pick it up. Fixes for 0.x go on the `0.x` branch.
