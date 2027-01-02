# Dialog

Asks for something before the page can go on. Uses the native `<dialog>`, so focus and Escape already work.

```html
<dialog class="om-dialog" aria-labelledby="title">
  <div class="om-dialog-head"><h2 class="om-heading" id="title">New project</h2><button class="om-btn om-ghost om-icon-btn" aria-label="Close">…</button></div>
  <div class="om-dialog-body om-stack">…</div>
  <div class="om-dialog-foot"><button class="om-btn">Cancel</button><button class="om-btn om-primary">Create project</button></div>
</dialog>
```

- Open it with `showModal()`. It fades and rises on its own, and leaves the same way. Close and Cancel need one line of yours: `onclick="this.closest('dialog').close()"`.
- The title is the task and the primary button repeats its verb: “New project”, “Create project”.
- To remove something, use `om-danger` in the foot and say what is lost. If it can be undone, skip the dialog and show a Message with Undo.
- Two or three fields. Longer forms get their own page.

See it: [`examples/components/Dialog.html`](../../examples/components/Dialog.html)
