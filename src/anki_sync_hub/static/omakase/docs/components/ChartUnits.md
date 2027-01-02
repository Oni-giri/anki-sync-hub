# ChartUnits

The same counts as ChartLoad, standing up. Good for four to eight people side by side.

```js
const chart = Omakase.chart(element, 'units', {
  states: [{ label: 'In progress', tone: 'blue' }, { label: 'In review', tone: 'amber' }],
  rows: [{ name: 'Maya', initials: 'MC', tone: 'purple', parts: [1, 2] }]
});
chart.update(newData);
```

- Up to 10 in a column each item is a block. Up to 30 they become lines in groups of five. Past that a block stands for several.
- Takes the same data as ChartLoad and ignores `total`.
- More than eight columns, or long names: use ChartLoad, which has room for both.

See it: [`examples/components/ChartUnits.html`](../../examples/components/ChartUnits.html)
