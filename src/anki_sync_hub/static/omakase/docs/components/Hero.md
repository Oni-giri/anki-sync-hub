# Hero

Opens a public page: what it is, who it is for, and one thing to do.

```html
<header class="om-hero">
  <h1 class="om-hero-title">Get to yes<br>sooner.</h1>
  <p class="om-hero-lead">Share a version, collect the comments, and get a clear answer.</p>
  <div class="om-cta">
    <a class="om-cta-main" href="/start">Open demo</a>
    <a class="om-cta-more" href="#how">See how it works</a>
  </div>
</header>
<figure class="om-showcase">…the product itself…</figure>
```

- The title is a plain claim in two short lines, on the left. The sentence and the button stand beside its last line, and below it on a phone.
- One `CallToAction`. Follow with the real product in `om-showcase`, never a stock picture. It starts on the page edge and runs off the right side, so it is large enough to read.
- For a faint pattern, add `om-ground`. The words then stay together in the middle. For a dark opening, use `EdgeLight` instead of this part.
- A product can have an opening of its own. [Cut paper](../../examples/landings/cut-paper.html) is one, drawn for Grove: the picture is its own, everything else comes from here.

See it: [`examples/components/Hero.html`](../../examples/components/Hero.html)
