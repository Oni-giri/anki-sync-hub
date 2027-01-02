# Metric

One number people check often, how it changed, and where it has been.

```html
<section class="om-metrics" aria-label="Project totals">
  <article class="om-card om-metric">
    <div class="om-metric-label"><span class="om-mark" data-tone="blue">…</span><span class="om-grow">Active projects</span><span class="om-delta" data-tone="green">…1</span></div>
    <div class="om-value">8</div>
    <div class="om-meta">In progress or review</div>
    <div id="active"></div>
  </article>
</section>
```

```js
Omakase.chart(document.getElementById('active'), 'spark', { values: [3, 5, 4, 3, 7, 5, 6, 9, 10, 8, 7, 8], tone: 'blue' });
```

- `spark` takes the form of the style: a line in Studio and Signal, capsules in Grove, steps in Atlas.
- Three or four in a row. `om-meta` says what is counted, in plain words.
- Values are oldest first, one per week, and the last one equals the large figure.

See it: [`examples/components/Metric.html`](../../examples/components/Metric.html)
