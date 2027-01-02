# Sidebar

The main navigation of a workspace: places first, then saved views, then people.

```html
<aside class="om-sidebar">
  <div class="om-row om-brand">… Folio</div>
  <nav class="om-nav-host" aria-label="Workspace">
    <button class="om-nav-item" aria-current="page">… Overview</button>
    <button class="om-nav-item">… All projects<span class="om-meta">12</span></button>
    <div class="om-nav-group">Workflow</div>
    <div class="om-nav om-tree">
      <button class="om-nav-item"><span class="om-status" data-tone="blue"></span>In progress<span class="om-meta">4</span></button>
    </div>
  </nav>
</aside>
```

- Give the root `om-app om-workspace`. Put the bar and the page beside it in `om-shell`; under 48rem the bar hides and you provide the menu button. Open the same links from it in a Dialog, in `<nav class="om-mobile-nav">`.
- `aria-current="page"` marks where you are; the selection slides to it.
- `om-tree` draws the branch lines for a group that belongs to the item above.
- Counts go at the end in `om-meta`. Leave out a count of zero.
- `om-rail` is the same bar with icons only.

See it: [`examples/components/Sidebar.html`](../../examples/components/Sidebar.html)
