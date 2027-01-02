# Status

Says where something stands. Each tone has its own shape, so it reads without colour.

```html
<span class="om-badge" data-tone="amber">In review</span>
<span class="om-status" data-tone="amber" aria-hidden="true"></span>
```

| `data-tone` | Means | Token |
| --- | --- | --- |
| `neutral` | Not started, no state | `om-neutral` |
| `blue` | Under way | `om-active` |
| `amber` | Waiting on someone | `om-waiting` |
| `green` | Finished and agreed | `om-done` |
| `red` | Late or broken | `om-alert` |
| `purple` | Repeats | `om-repeat` |

- The tone names are fixed words, not colours: `blue` is slate-blue in Atlas and leaf green in Grove.
- `om-badge` carries its word. `om-status` is the mark alone, for a row that already has one.
- Never use a tone for decoration or for a category.

See it: [`examples/components/Status.html`](../../examples/components/Status.html)
