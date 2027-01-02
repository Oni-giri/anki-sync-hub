# Exchange

A question and its answer. What you said sits in a bubble. The answer is plain text at reading size, because it is the page.

```html
<article class="om-msg" data-from="you">
  <span class="om-msg-label">You</span>
  <div class="om-msg-said">
    <div class="om-msg-bubble">Which projects are waiting on a client?</div>
    <div class="om-msg-tools">…copy, edit…</div>
  </div>
</article>
<article class="om-msg" data-from="folio">
  <span class="om-msg-label">Folio</span><span class="om-msg-mark">…</span>
  <div class="om-steps"><button class="om-steps-line" type="button" aria-expanded="false">Read 12 projects…</button><ol hidden>…</ol></div>
  <p>Four projects are waiting on a client.</p>
  <figure class="om-msg-figure"><header><h2>Days without an answer</h2></header><div>…chart…</div></figure>
  <div class="om-msg-asks">…a reply to press…</div>
  <div class="om-msg-tools">…copy, good, not helpful, try again…</div>
</article>
```

- **Keep the page still.** Put the question at the top and write the answer below it. Do not scroll while someone reads.
- **Lead with the answer.** The chart or table follows the sentence it supports.
- **Show the work in one line.** While it works, `om-status om-working` fills beside what is being read. Afterwards the line says what was read, and opens for the detail.
- **Offer the likely reply** in `om-msg-asks`, in the words the reader would use. One to five, on the last answer only.
- Tables and code go in `om-msg-figure` with `data-flush="true"`. Charts go in it without.
- Always write both `om-msg-label` names. Atlas prints them in the margin; the other styles use sides and the mark.
- `data-live="true"` lets a new message arrive gently. Leave it off for messages that were already there.
- Put messages inside `om-chat-frame` and `om-chat-main`, which set the distances. `Chat` shows the whole page.

See it: [`examples/components/Exchange.html`](../../examples/components/Exchange.html)
