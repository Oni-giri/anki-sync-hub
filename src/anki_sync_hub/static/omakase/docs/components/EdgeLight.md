# EdgeLight

A dark section with one still light, and a panel whose top edge catches it. It opens a page, or closes it.

```html
<section class="om-app om-lit" data-theme="studio-dark" data-density="comfortable">
  <div class="om-lit-copy">
    <h2>See what’s waiting<br>on you.</h2>
    <p>Every project, review and sign-off in one place.</p>
    <div class="om-cta">…</div>
  </div>
  <div class="om-lit-panel">…the product itself…</div>
</section>
```

| Style | The light |
| --- | --- |
| Studio | A spotlight from above |
| Signal | Beams, with their reflection |
| Grove | A sun behind the panel, and its rings |
| Atlas | Lit steps and a ruler, with hard edges |

- Set `data-theme` to the page’s own style with `-dark`: `grove-dark` on a Grove page. It stays dark when the page is light. If people can change the style, call `Omakase.theme(section, 'grove', 'dark')`.
- One per page. If it opens the page, close with a plain section.
- The panel holds something real from the product, built from the normal parts. It runs off the bottom of the section, so show its top, not all of it.
- Keep the copy to a headline of two lines, one sentence and a `CallToAction`.
- The light stays where it is. It does not follow the pointer, and it does not arrive.
- Do not use it with a `Ground` in the same section.

See it: [`examples/components/EdgeLight.html`](../../examples/components/EdgeLight.html)
