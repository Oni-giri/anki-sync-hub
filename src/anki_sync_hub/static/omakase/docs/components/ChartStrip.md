# ChartStrip

The smallest way to show parts of a whole: one line, each share named above it.

```js
const chart = Omakase.chart(element, 'strip', { parts: [{ label: 'In progress', tone: 'blue', value: 4 }, { label: 'Approved', tone: 'green', value: 4 }] });
chart.update(newData);
```

- Works at any count, because only shares are drawn.
- Five parts at most, and none under about 8% or its label has no room. Then use ChartBars.

See it: [`examples/components/ChartStrip.html`](../../examples/components/ChartStrip.html)
