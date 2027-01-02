# Button

Starts an action. One primary button per view; everything else is quieter.

```html
<button class="om-btn om-primary" type="button">New project<kbd class="om-kbd">N</kbd></button>
<button class="om-btn" type="button">Cancel</button>
<button class="om-btn om-ghost" type="button">Export</button>
<button class="om-btn om-icon-btn" type="button" aria-label="More" data-tip="More">…</button>
<button class="om-btn om-danger" type="button">Remove draft</button>
```

| Class | Use |
| --- | --- |
| `om-primary` | The one thing this view is for |
| none | Any other action |
| `om-ghost` | Toolbars and dialog corners, where an outline would be noise |
| `om-danger` | Removing something for good, inside a confirmation only |
| `om-icon-btn` | An icon alone. Needs `aria-label`; add `data-tip` |
| `om-sm`, `om-lg` | Inside a message; opening a page |

- For the main button of a public page, use `CallToAction`.
- Name the result: “Create project”, never “OK” or “Submit”.
- Use a real `<button>`, or `<a class="om-btn">` when it goes somewhere.
- `disabled` for unavailable, `aria-busy="true"` while working.

See it: [`examples/components/Button.html`](../../examples/components/Button.html)
