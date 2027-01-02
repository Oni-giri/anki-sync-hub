# Space

Three distances and three lines cover almost every layout. Use them before you reach for a number.

| Distance | Compact | From | To |
| --- | --- | --- | --- |
| `om-gutter` | 24px | The edge of a page or side pane | What is in it |
| `om-pad` | 16px | The edge of a box | What is in it |
| `om-gap` | 12px | One thing | Its neighbour |

On a phone, a pane uses `om-pad` where it had `om-gutter`. `data-density="comfortable"` raises all three.

| Line | Says |
| --- | --- |
| `om-line` | These are separate. Nothing happens if you press here |
| `om-edge` | You can press this |
| `om-field-line` | You can type here |

- **One edge.** In a column, the title, the text, every box and the message box start on the same line. If you can count two left edges, remove one.
- **Align what people see.** A borderless button has empty padding around its icon. Pull it out so the icon meets the edge: `margin-inline-end: calc(var(--om-bleed) * -1)`.
- **Closeness is grouping.** A question and its answer are 24px apart, the next question 40px. Never space related and unrelated things the same.
- **Corners nest.** An outer corner is the inner corner plus the space between them. `Composer` works its own out from its button.
- **One box deep.** A pane with a border does not need a bordered sheet inside it.

See it: [`examples/components/Space.html`](../../examples/components/Space.html)
