# Avatar

A person, by initials or photo. Always beside their name, or with it in a tooltip.

```html
<span class="om-row"><span class="om-avatar" data-tone="purple" aria-hidden="true">MC</span>Maya Chen</span>
<span class="om-avatars" role="group" aria-label="Project leads"><span class="om-avatar" data-tone="blue" data-tip="Jules Roy">JR</span>…</span>
```

- A person keeps the same tone everywhere. It carries no meaning, so do not read it as a status.
- For a photo, put an `<img alt="">` inside.
- Past five in a group, end with a Count.

See it: [`examples/components/Avatar.html`](../../examples/components/Avatar.html)
