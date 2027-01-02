# ChartLoad

How much of each person’s work is still active, counted in pieces against their own total.

```js
const chart = Omakase.chart(element, 'load', {
  states: [{ label: 'In progress', tone: 'blue' }, { label: 'In review', tone: 'amber' }],
  rows: [{ name: 'Maya', initials: 'MC', tone: 'purple', parts: [1, 2], total: 4 }]
});
chart.update(newData);
```

| Field | What it is |
| --- | --- |
| `states` | The parts of a row, in order, each with a `label` and a `tone` |
| `rows[].parts` | One number for each state |
| `rows[].total` | Everything the row could hold. The rest is drawn as open room |
| `rows[].names` | Optional: a list of names for each state, shown while one piece is one item |

- Scales by itself: one piece is one item until a row passes 12, then 5, 10, 25 and so on. `chart.note` says so in words; show it under the title.
- Two or three states. For totals without people, use ChartBars.

See it: [`examples/components/ChartLoad.html`](../../examples/components/ChartLoad.html)
