# Search

Finds something in the current list as you type.

```html
<label class="om-search">
  <!-- Omakase.icon('search') -->
  <input type="search" aria-label="Search projects" placeholder="Search projects">
  <kbd class="om-kbd" aria-hidden="true">⌘K</kbd>
</label>
```

- One per page, in the top bar. Name what it searches: “Search projects”.
- Show the shortcut only if it works. Escape clears the text.
- With no result, show an Empty state that offers to clear the search.

See it: [`examples/components/Search.html`](../../examples/components/Search.html)
