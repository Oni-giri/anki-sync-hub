# Workspace

A full working page: Sidebar, Topbar, Metric, two charts and a Table, ready to copy.

```html
<div class="om-app om-workspace" data-density="compact">
  <div class="om-shell">
    <aside class="om-sidebar">…</aside>
    <main class="om-main">
      <header class="om-topbar">…</header>
      <div class="om-content">
        <section class="om-metrics">…</section>
        <section class="om-grid om-report">…two charts…</section>
        <div class="om-results">…table…</div>
      </div>
    </main>
  </div>
</div>
```

- Read it top to bottom: how are we doing, who is busy, then the list itself.
- Each style leads with the charts it draws best: columns and a strip in Studio and Signal, load and petals in Grove, load and shared bars in Atlas. Any other pair works too.
- It answers to its own width, not the window’s, so it also fits in a panel.

See it: [`examples/components/Workspace.html`](../../examples/components/Workspace.html)
