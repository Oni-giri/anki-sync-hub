# SegmentedControl

Two to four choices that change what is shown right here. The raised thumb slides to the one you pick.

```html
<div class="om-tabs om-segmented" role="group" aria-label="Period">
  <button class="om-tab" type="button" aria-pressed="true">7 days</button>
  <button class="om-tab" type="button" aria-pressed="false">30 days</button>
</div>
<div class="om-button-group" role="group" aria-label="View">
  <button class="om-btn om-icon-btn" type="button" aria-label="List" aria-pressed="true">…</button>
  <button class="om-btn om-icon-btn" type="button" aria-label="Board" aria-pressed="false">…</button>
</div>
```

- `om-segmented` for words in small places such as a card head. `om-button-group` for icons, or words at full control height.
- You move `aria-pressed`; the thumb follows it.
- For a change of page or section, use Tabs. For five or more choices, use a select.

See it: [`examples/components/SegmentedControl.html`](../../examples/components/SegmentedControl.html)
