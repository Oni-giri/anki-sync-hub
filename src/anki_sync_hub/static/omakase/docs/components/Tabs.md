# Tabs

Moves between parts of the same thing, such as a project’s files and feedback.

```html
<div class="om-tabs" role="tablist" aria-label="Project">
  <button class="om-tab" role="tab" aria-selected="true" aria-controls="overview">Overview</button>
  <button class="om-tab" role="tab" aria-selected="false" aria-controls="files" tabindex="-1">Files</button>
</div>
<div class="om-tabpanel" role="tabpanel" id="overview">…</div>
```

- You provide the behaviour: arrow keys move between tabs, and only the current tab takes focus from Tab.
- One or two words each. More than six means the page needs navigation instead.
- To switch the view of one card, use SegmentedControl.

See it: [`examples/components/Tabs.html`](../../examples/components/Tabs.html)
