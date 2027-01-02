# Topbar

Where you are, search, and the main action of the page.

```html
<header class="om-topbar">
  <div class="om-row om-crumb"><span class="om-muted">Folio</span><span class="om-crumb-sep">›</span><span class="om-crumb-page om-label">Overview</span></div>
  <label class="om-search">…</label>
  <button class="om-topbar-export om-btn om-ghost"><span class="om-topbar-text">Export</span></button>
  <button class="om-topbar-new om-btn om-primary">New project</button>
</header>
```

- Sits inside `om-main` under a `om-workspace` root. It answers to its own width: the path goes first, then button words, then search takes its own row.
- One primary button. Anything used less often belongs in the page.

See it: [`examples/components/Topbar.html`](../../examples/components/Topbar.html)
