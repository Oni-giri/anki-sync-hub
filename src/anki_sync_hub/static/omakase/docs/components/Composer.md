# Composer

Where people write to an assistant or a colleague. The box grows with the text, up to about eight lines.

```html
<form class="om-composer">
  <div class="om-composer-chips"><span class="om-chip">Meridian<button type="button" aria-label="Remove Meridian">…</button></span></div>
  <textarea rows="1" aria-label="Message Folio" placeholder="Reply to Folio"></textarea>
  <div class="om-composer-row">
    <button class="om-btn om-ghost om-icon-btn" type="button" aria-label="Add a project or file">…</button>
    <select class="om-input" aria-label="How Folio answers">…</select>
    <button class="om-btn om-primary om-icon-btn om-send" aria-label="Send">…</button>
  </div>
</form>
```

- Enter sends. Shift with Enter starts a new line.
- With nothing to send, the button is grey and off. While an answer arrives, Stop takes its place: `<button class="om-btn om-icon-btn om-send om-stop" type="button" aria-label="Stop">`.
- While an answer arrives, Stop shows. As soon as there is text, Send joins it and adds the message to `Queue`.
- To edit a sent message, put `om-composer-edit` first in the box, with Cancel. Keep the old version and its answers, and let people step back to it.
- `@` and a few letters list what can be named: `om-chat-menu om-name-menu`, a `listbox` of six at most. Enter picks. The name stays in the sentence and the thing itself joins as a chip.
- Take files by button, by drop and by paste. Set `data-drop="true"` while a file is over the page.
- Up arrow in an empty box brings the last message back.
- Name a choice by its result: “Quick answer”, not “Quick”.

See it: [`examples/components/Composer.html`](../../examples/components/Composer.html)
