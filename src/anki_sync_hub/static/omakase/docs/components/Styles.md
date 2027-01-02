# Styles

Four styles share one markup: `studio`, `signal`, `grove` and `atlas`, each in light and dark.

| Style | Character | Use it for |
| --- | --- | --- |
| Studio | Black on white, flat marks, hatching for what is open | The default. Tools people keep open all day |
| Signal | Cool blue, light tints with a bright edge | Dashboards and anything read at a glance |
| Grove | Greens and one orange, soft gradients, round corners | Friendly client-facing products |
| Atlas | Ink, slate and ember, square slabs, ruled lines, mono figures | Dense, technical or editorial work |

Set the style and mode in one attribute, on the root or any ancestor:

```html
<html data-theme="grove-dark">
  <body class="om-app" data-density="compact">
```

- Pick one style per product. Never mix two styles on one screen; the picture above is a comparison, not a layout.
- A section in the other mode is a root of its own: `<section class="om-app" data-theme="studio-dark">`. With `data-theme` alone it keeps the colours of the page around it.
- `data-density="comfortable"` raises row height, padding and text to 16px. Use it for public pages and touch.
- `Omakase.theme(document.documentElement, 'grove', 'auto')` follows the reader’s light or dark setting. It returns a function that stops following; choosing a mode again stops it too. Call it in `<head>`, so the page never shows the other mode first.

See it: [`examples/components/Styles.html`](../../examples/components/Styles.html)
