# Icons

Line icons from Lucide, drawn on a 24px grid with a 1.75 stroke. There are 173 in the set.

```js
button.innerHTML = Omakase.icon('plus', 16) + 'New project';
```

- 16px in buttons and inputs, 17px in navigation, 18px on metric cards, 15px inside a tile.
- An icon takes the colour of the text around it. Grove tints its body and Atlas squares its ends; both happen by themselves.
- An icon-only button needs `aria-label` and `data-tip`. Icons beside text are hidden from screen readers already.
- Every name is in [`docs/icons.md`](../icons.md), and in `Omakase.icons`. In React: `<span dangerouslySetInnerHTML={{ __html: Omakase.icon('plus') }} />`. Do not mix in another icon family, and do not use emoji.

See it: [`examples/components/Icons.html`](../../examples/components/Icons.html)
