# ChartDays

Long, busy daily series such as reviews or visits.

```js
const chart = Omakase.chart(element, 'days', { values: dailyReviews, tone: 'amber' });
chart.update(newData);
```

- One line per day up to 90. Past that a bar adds up a week, and `chart.note` says so.
- Weekends will dip; that is information, so do not smooth it away.

See it: [`examples/components/ChartDays.html`](../../examples/components/ChartDays.html)
