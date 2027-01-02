# DocumentCard

Something longer than a message: a letter, a brief, a table. It opens beside the conversation, so both stay in view.

```html
<button class="om-doc-card" type="button" aria-pressed="false">
  <span class="om-tile" data-tone="blue">…</span>
  <span><b>Follow-up to Northline</b><span class="om-meta">Email draft</span></span>
  <svg class="om-icon">…chevron-right…</svg>
</button>
```

- Its edge and its arrow say it can be pressed. Never give either to a card that does nothing.
- `aria-pressed="true"` while its document is open.
- The second line says where it stands: “Email draft”, “Sending in 4”, “Sent at 19:52”.
- The document itself is `om-chat-doc`: a title, the text on the pane’s own ground, and one primary action. Say whether it can be edited, and say so once it has been.

See it: [`examples/components/DocumentCard.html`](../../examples/components/DocumentCard.html)
