# ChartProgress

The same measure for several people, always out of 100.

```js
const chart = Omakase.chart(element, 'progress', { rows: [{ name: 'Maya', initials: 'MC', tone: 'purple', value: 1, total: 4 }], tone: 'green' });
chart.update(newData);
```

- `tone` colours the bars. The tone on a row belongs to the avatar.
- Works at any count, since only the share is drawn. The counts stay in the figure on the right.
- Compare shares here, amounts in ChartLoad.

See it: [`examples/components/ChartProgress.html`](../../examples/components/ChartProgress.html)
