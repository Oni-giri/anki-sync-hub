# ChartSteps

A level that holds, then changes: stock, headcount, open projects.

```js
const chart = Omakase.chart(element, 'steps', { values: [3, 5, 4, 3, 7, 5, 6, 9, 10, 8, 7, 8], tone: 'blue', unit: 'week' });
chart.update(newData);
```

- The present stands as a solid block and older readings step back in grey.
- Prefer it to ChartTrend when a slope between two readings would suggest something that did not happen.
- Holds a year of weeks.

See it: [`examples/components/ChartSteps.html`](../../examples/components/ChartSteps.html)
