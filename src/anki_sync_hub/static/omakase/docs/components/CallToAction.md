# CallToAction

The one button a public page is for, with at most one quieter neighbour.

```html
<div class="om-cta">
  <a class="om-cta-main" href="/demo">Open demo</a>
  <a class="om-cta-more" href="#how">See how it works</a>
</div>
```

The arrow, the tile and the play mark are drawn by the stylesheet. Write only the words; each style does the rest.

| Style | Main button | Neighbour |
| --- | --- | --- |
| Studio | Lit, with an arrow | Text with a play mark |
| Signal | Lit, with an arrow in a tile | Outline |
| Grove | Lit and round, with an arrow | Outline |
| Atlas | A key with a solid side, and a cell for the arrow | Outline |

- One `om-cta` in the hero, and the same one again at the end of a long page. Never two different ones.
- The label matters more than the colour. Say what happens next in two or three words: “Open demo”, “Start a project”. Never “Submit” or “Learn more”.
- Use the neighbour for people who are not ready yet. In Studio it has a play mark, so it should lead to a tour or a film.
- On a picture, add `data-on="dark"` or `data-on="light"` to `om-cta`. It says how light the picture is.
- In `SiteNav`, use `om-cta-main om-sm`: the same surface, words only.
- While it works, set `aria-busy="true"` and change the words to “Opening”. When it is done, set `data-done`.
- It is 52px high, and 44px or more in a top bar on touch.
- Inside the product, use `Button`. This one is for public pages.

See it: [`examples/components/CallToAction.html`](../../examples/components/CallToAction.html)
