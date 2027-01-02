# SendWithUndo

A few seconds to change your mind about something that cannot be taken back, such as an email.

```html
<div class="om-chat-sending">
  <span class="om-chat-sent"><span class="om-status om-sending" data-tone="blue" style="--om-turn:75%"></span>Sending in 4</span>
  <button class="om-btn om-chat-go" type="button">Undo</button>
</div>
<p class="om-msg-event"><span class="om-status" data-tone="green"></span>You sent “Follow-up to Northline” at 19:52</p>
```

- The assistant writes; the person sends. Never send for them.
- Five seconds. Lower `--om-turn` once a second and the mark runs down.
- Lock the text while it counts, and put Undo where Send was.
- Afterwards, leave one line in the conversation that says what went and when.

See it: [`examples/components/SendWithUndo.html`](../../examples/components/SendWithUndo.html)
