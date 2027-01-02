# Field

A label with one input, select or text area, and room for a hint or an error.

```html
<label class="om-field">
  <span class="om-label">Project name</span>
  <input class="om-input" placeholder="e.g. Meridian" aria-invalid="true" aria-describedby="name-error">
  <span class="om-error" id="name-error">Enter a project name.</span>
</label>
<select class="om-input" aria-label="Filter by status">…</select>
```

- Every input has a visible label. A placeholder is an example, never the label.
- An error says what to do: “Enter a project name.” Set `aria-invalid="true"` and point `aria-describedby` at it.
- Show an error after the person leaves the field or submits, not while they type.
- A hint goes in the same place as an error: `<span class="om-hint" id="name-hint">…</span>`, also named in `aria-describedby`.
- Use the native `<select>`. Where the browser allows, the open list matches the rest.

See it: [`examples/components/Field.html`](../../examples/components/Field.html)
