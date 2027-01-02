# Source

Proof beside a claim. It names where a sentence comes from, right after the sentence.

```html
<p><i data-lit="true">Northline went quiet after 18 December.</i>
  <button class="om-cite" type="button" aria-expanded="true" aria-label="Source: Northline thread">…Northline thread</button>
  <span class="om-cite-card" role="note" style="left:0;top:28px">
    <b>…Northline thread</b><span class="om-meta">Jules Roy, 18 December</span><span>“Here’s round two…”</span>
  </span>
</p>
```

- Use a name people know, “Northline thread”, never a number. A number has to be looked up.
- Opening it lights the sentence it backs with `data-lit`, and shows the exact line it came from.
- One open at a time. Escape or a press elsewhere closes it.
- Keep the card inside the column. Open it above when there is no room below.
- Cite what someone might doubt or act on, not every sentence. An answer with nothing behind it gets no source.

See it: [`examples/components/Source.html`](../../examples/components/Source.html)
