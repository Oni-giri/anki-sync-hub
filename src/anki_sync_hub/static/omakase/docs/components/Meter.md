# Meter

A single share, small enough to sit in a row or a card. For anything with a title, use a chart.

```html
<progress class="om-progress" data-tone="green" aria-label="Approval rate" max="100" value="33"></progress>
<div class="om-distribution" role="img" aria-label="24 hours logged, 6 planned, 10 free">
  <i data-tone="blue" style="width:60%"></i><i data-tone="amber" style="width:15%"></i>
</div>
<span class="om-ring" data-tone="blue" style="--om-progress:75%">75%</span>
```

- Write the figure nearby; the bar alone is only an impression.
- `om-ring` splits into `--om-ring-steps` parts, four by default. Set it to the real number when there are few things to count.

See it: [`examples/components/Meter.html`](../../examples/components/Meter.html)
