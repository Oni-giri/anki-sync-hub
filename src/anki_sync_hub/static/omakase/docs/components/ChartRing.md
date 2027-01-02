# ChartRing

One share against the rest, with both numbers beside it.

```js
const chart = Omakase.chart(element, 'ring', { value: 4, total: 12, label: 'Approved by clients', rest: 'Still open', tone: 'green' });
chart.update(newData);
```

- One segment per item up to 40, one unbroken arc past that.
- Only for a single share. Never several rings to compare; use ChartProgress.

See it: [`examples/components/ChartRing.html`](../../examples/components/ChartRing.html)
