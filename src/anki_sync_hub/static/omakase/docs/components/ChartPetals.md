# ChartPetals

All the parts of a whole around one headline figure. Point at a petal or a status to read it.

```js
const chart = Omakase.chart(element, 'petals', {
  parts: [
    { label: 'In progress', tone: 'blue', value: 4, names: ['Form & Field', 'Alder Press', 'Arc Office', 'Tide'] },
    { label: 'Approved', tone: 'green', value: 4 }
  ],
  caption: 'approved by clients'
});
chart.update(newData);
```

- The figure is the share of the last part, or of `headline`, counted from 0.
- Full petals up to 14, groups of five up to 36, then a petal stands for several.
- Every petal is a button, so names can be reached by touch and keyboard. A click pins it.
- One per page. It needs about 280px of width.

See it: [`examples/components/ChartPetals.html`](../../examples/components/ChartPetals.html)
