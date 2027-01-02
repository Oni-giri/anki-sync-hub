# Queue

What people send while an answer is still being written. It waits above the composer, in order.

```html
<div class="om-queue">
  <p class="om-meta">Up next</p>
  <ol>
    <li><span>Who has room for a new project?</span>
      <button class="om-btn om-ghost om-icon-btn" aria-label="Stop and send now">…</button>
      <button class="om-btn om-ghost om-icon-btn" aria-label="Edit">…</button>
      <button class="om-btn om-ghost om-icon-btn" aria-label="Remove">…</button></li>
  </ol>
</div>
```

- The next one goes by itself when the answer ends.
- If the reader presses Stop, hold the queue and say so: “On hold, because you stopped”. They decide what happens next.
- Edit takes the message back into the composer. If something is already typed there, the two change places.
- Never refuse a message because the assistant is busy.

See it: [`examples/components/Queue.html`](../../examples/components/Queue.html)
