# Table

Rows of the same kind of thing. The row label stays readable, and the whole row opens it.

```html
<div class="om-results"><div class="om-scroll" role="region" aria-label="Project results" tabindex="0">
  <table class="om-table">
    <thead><tr><th scope="col">Project</th><th scope="col">Status</th></tr></thead>
    <tbody>
      <tr class="om-row-link">
        <th scope="row"><button class="om-btn om-row-action"><span class="om-tile" data-tone="purple">…</span>Meridian</button></th>
        <td><span class="om-badge" data-tone="amber">In review</span></td>
      </tr>
    </tbody>
  </table>
</div></div>
```

- The button in the row header covers the row, so there is one action per row and it works from the keyboard. Put anything else on the page it opens.
- Figures use `om-num` to align right. Second-level text uses `om-muted`.
- `om-scroll` lets a narrow screen slide the table; do not hide columns.
- Filters go above it in `<div class="om-filters">`, each one a `<select class="om-input om-filter">` or a SegmentedControl.
- No zebra stripes and no vertical lines.

See it: [`examples/components/Table.html`](../../examples/components/Table.html)
