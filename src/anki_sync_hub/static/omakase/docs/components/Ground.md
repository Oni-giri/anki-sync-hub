# Ground

A faint pattern behind the words of a public page. It gives an empty hero some ground to stand on.

```html
<header class="om-hero om-ground" data-ground="dots">
  <h1 class="om-hero-title">Know where every<br>project stands.</h1>
  <p class="om-hero-lead">Every project, review and sign-off in one place.</p>
  <div class="om-cta">…</div>
</header>
```

| Style | `dots` | `lines` |
| --- | --- | --- |
| Studio | Small dots | Relief, as on a map |
| Signal | A fine grid of dots | Waves |
| Grove | Staggered dots | Growth rings |
| Atlas | Crosses, on the right | Stepped terrain, on the right |

- One ground per page, at the top. Use dots or lines, never both.
- Use `dots` for a plain page and `lines` when the page needs more character.
- It fades before every edge and goes quiet behind the headline. Keep the words in the middle, or on the left in Atlas, so that still holds.
- It never moves and does not follow the pointer. Do not animate it.
- Not behind a product picture, a table or a form, and not inside the product.

See it: [`examples/components/Ground.html`](../../examples/components/Ground.html)
