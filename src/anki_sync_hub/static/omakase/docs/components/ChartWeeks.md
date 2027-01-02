# ChartWeeks

Each week against the same limit, so there is always a sense of how full it was.

```js
const chart = Omakase.chart(element, 'weeks', { values: [3, 5, 4, 3, 7, 5, 6, 9, 10, 8, 7, 8], tone: 'blue', unit: 'week' });
chart.update(newData);
```

- The scale is rounded up from the highest value, and the room above each bar is part of the picture.
- The last 40% keep their colour, older weeks step back, and the present is the strongest.
- Best between 8 and 26 weeks. It holds 52.

See it: [`examples/components/ChartWeeks.html`](../../examples/components/ChartWeeks.html)
