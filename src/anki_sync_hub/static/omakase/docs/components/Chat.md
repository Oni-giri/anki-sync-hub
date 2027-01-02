# Chat

A full page for talking to an assistant that knows the reader’s work: Conversations, Exchange, Composer and a document beside them.

```html
<div class="om-app om-chat" data-density="compact">
  <div class="om-chat-frame" data-side="open">
    <aside class="om-sidebar om-chat-side">…</aside>
    <main class="om-chat-main">
      <header class="om-chat-head" data-ruled="true"><h1>Waiting on clients</h1>…</header>
      <div class="om-chat-scroll"><div class="om-chat-thread">…messages…</div></div>
      <div class="om-chat-foot">…composer, and one line of advice…</div>
    </main>
    <aside class="om-chat-doc" aria-label="Document">…</aside>
  </div>
</div>
```

| Set on `om-chat-frame` | Does |
| --- | --- |
| `data-side="shut"` | Slides the list away. Offer “Show list” and “New conversation” in the head |
| `data-drawer="true"` | Opens the list over the page when it is narrow |

- The title, the text, every box and the composer share two edges. Set `--om-chat-w` to change how far apart they are.
- It answers to its own width, not the window’s. Below 68rem the document covers part of the thread; below 52rem it takes the whole width and the list becomes a drawer.
- A new conversation is `om-chat-new`: one question, the composer and three or four things to ask. Leave the title out of the head there, and leave out “New conversation” too, because it would do nothing.
- Nothing scrolls while an answer is written. When there is more to read below, show `om-chat-latest`: “More below” while it is being written, “Latest” after.
- When someone edits a message, `om-msg-turns` under it moves between the versions. Each version keeps what came after it.
- Always keep one line under the composer that says answers can be wrong.

See it: [`examples/components/Chat.html`](../../examples/components/Chat.html)
