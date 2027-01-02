# Message

Tells people what just happened, or what they should know before going on.

```html
<div class="om-toast om-notice om-cluster" role="status">
  <span class="om-status" data-tone="green" aria-hidden="true"></span>
  <span class="om-grow">Project created.</span>
  <button class="om-btn om-sm">Undo</button>
</div>
<div class="om-notice" data-tone="amber">Three projects have waited for feedback for more than a week.</div>
```

- `om-toast` floats in the corner after an action. Short, past tense, with Undo where it can be undone. Keep it at least six seconds, and longer while the pointer or focus is on it.
- `om-notice` stays in the page and takes a tone.
- An error in a field belongs under that field, never in a toast.

See it: [`examples/components/Message.html`](../../examples/components/Message.html)
