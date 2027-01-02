# ChartBars

Totals side by side on one rounded scale, with last week marked on each.

```js
const chart = Omakase.chart(element, 'bars', {
  rows: [{ label: 'In review', tone: 'amber', value: 4, before: 5 }],
  beforeLabel: 'Last week'
});
chart.update(newData);
```

- `before` is optional. Leave it out and the marker and its key go away.
- `total` sets what the percentages are of; without it, the sum of the rows.
- `share: false` leaves the percentages out, for things that do not add up to a whole, such as days waited. `before` can then mark a usual value instead of last week.
- A value below zero gets no bar, but its figure is real. `null` reads “No data”.
- Works at any size: the scale picks steps of 1, 2 or 5 times a power of ten, never more than four.
- Two to eight rows. The first choice when people need to read exact values.

See it: [`examples/components/ChartBars.html`](../../examples/components/ChartBars.html)
