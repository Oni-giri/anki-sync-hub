# Tooltip

A short name for something that shows only an icon, initials or a mark. Add `data-tip`; there is no script.

```html
<button class="om-btn om-icon-btn" aria-label="Board" data-tip="Board">…</button>
```

- One to four words, no full stop. Never the only place for something people need.
- Appears on hover and on keyboard focus. `data-tip-end="true"` lines it up with the right edge.
- `aria-label` still carries the name for screen readers.

See it: [`examples/components/Tooltip.html`](../../examples/components/Tooltip.html)
