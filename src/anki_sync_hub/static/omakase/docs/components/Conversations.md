# Conversations

Past conversations, newest first, grouped by when they happened.

```html
<aside class="om-sidebar om-chat-side">
  <div class="om-chat-brand">…</div>
  <button class="om-nav-item" type="button">New conversation</button>
  <label class="om-search">…</label>
  <nav class="om-chat-list" aria-label="Conversations">
    <div class="om-nav-group">Today</div>
    <div class="om-chat-entry">
      <button class="om-nav-item" type="button" aria-current="page">Waiting on clients</button>
      <button class="om-btn om-ghost om-icon-btn om-chat-more" type="button" aria-label="More for Waiting on clients">…</button>
    </div>
  </nav>
  <div class="om-chat-undo"><span>Deleted “Autumn plan”</span><button class="om-btn om-sm" type="button">Undo</button></div>
</aside>
```

- Name a conversation in two to four words that fit the width. The first question is rarely a good name.
- The open conversation always shows its menu, so people learn where it is. The others show theirs under the pointer, and always on touch.
- Delete at once and offer Undo for eight seconds. Do not ask “Are you sure?”.

See it: [`examples/components/Conversations.html`](../../examples/components/Conversations.html)
