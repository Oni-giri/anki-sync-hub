// The text of a card: its fields, and the window that changes them.
import { Refused } from "./api.js";
import { html, useEffect, useLayoutEffect, useLoad, useRef, useState } from "./lib.js";
import { Icon } from "./parts.js";

// Longer answers are hard to remember.
const LONG = 110;

export function LongAnswer({ text, advice = "Try one fact." }) {
  return text.trim().length > LONG && html`
    <p class="ak-hint" data-tone="amber"><${Icon} name="circle-alert" />Long answers are hard to remember. ${advice}</p>
  `;
}

const rows = (text, least) =>
  Math.min(8, Math.max(least, text.split("\n").reduce((all, line) => all + 1 + Math.floor(line.length / 48), 0)));

// A note that is being changed: how it was read, and only the fields that were touched since.
export function useNote(hub, id) {
  const load = useLoad(() => hub.api.get(`notes/${id}`), id);
  const [read, setRead] = useState(null);
  const [draft, setDraft] = useState({});
  const [saving, setSaving] = useState(false);
  const [trouble, setTrouble] = useState("");
  useEffect(() => {
    setDraft({});
    setTrouble("");
    setRead(load.data?.note ?? null);
  }, [load.data]);

  const note = read?.id === id ? read : null;
  const fields = Object.fromEntries(
    (note?.fields ?? []).filter(({ name, value }) => name in draft && draft[name] !== value).map(({ name }) => [name, draft[name]]),
  );
  const set = (name) => (event) => setDraft((old) => ({ ...old, [name]: event.target.value }));
  // Returns the saved note, or nothing if it could not be saved.
  const save = async () => {
    setSaving(true);
    setTrouble("");
    try {
      const { note: saved } = await hub.api.patch(`notes/${id}`, { mod: note.mod, fields });
      setRead(saved);
      setDraft({});
      return saved;
    } catch (problem) {
      const now = problem instanceof Refused && problem.body.note;
      if (now) {
        // What was typed here stays, unless that field is of another kind now.
        const kind = new Map(note.fields.map((field) => [field.name, field.formatted]));
        setDraft((old) => Object.fromEntries(
          now.fields.filter(({ name, formatted }) => name in old && kind.get(name) === formatted).map(({ name }) => [name, old[name]]),
        ));
        setRead(now);
        setTrouble("This card was changed on another device. Look at it again before you save it.");
      } else {
        setTrouble(problem instanceof Refused ? problem.message : "No connection to the hub. Your text is still here.");
      }
      return null;
    } finally {
      setSaving(false);
    }
  };
  return { load, note, draft, set, fields, changed: Object.keys(fields).length > 0, save, saving, trouble, setTrouble };
}

export function NoteFields({ form, first }) {
  return form.note.fields.map((field, index) => {
    const { name, value, formatted, lang } = field;
    const text = form.draft[name] ?? value;
    const id = `edit-${index}`;
    return html`
      <div key=${name} class="om-field">
        <label for=${id}>${name}</label>
        <textarea id=${id} class="om-input" ref=${index ? undefined : first} name=${name} value=${text}
          lang=${lang} rows=${rows(text, index ? 2 : 1)} required=${!index && Boolean(value.trim())} maxlength="100000"
          data-code=${formatted ? "" : undefined} spellcheck=${formatted ? "false" : undefined}
          aria-describedby=${formatted ? `${id}-about` : undefined} onInput=${form.set(name)} />
        ${formatted && html`<p id=${`${id}-about`} class="ak-aside">This field has formatting.</p>`}
        ${!formatted && index === 1 && html`<${LongAnswer} text=${text} />`}
      </div>
    `;
  });
}

export const Trouble = ({ text }) => text && html`<p class="ak-trouble" data-tone="red" role="alert">${text}</p>`;

export function EditCard({ hub, note: id, onSaved, onClose }) {
  const dialog = useRef(null);
  const first = useRef(null);
  const form = useNote(hub, id);
  const { load, note } = form;
  useEffect(() => {
    if (!load.error) return;
    hub.say({ text: load.error instanceof Refused ? load.error.message : "No connection to the hub. Try again." });
    onClose();
  }, [load.error]);
  // A quick answer opens the window complete, and a slow one shows that it is coming.
  const shown = Boolean(note) || load.stage === "slow" || load.stage === "long";
  useLayoutEffect(() => {
    if (shown && !dialog.current.open) dialog.current.showModal();
    first.current?.focus();
  }, [shown, Boolean(note)]);

  const close = () => dialog.current.close();
  const save = async (event) => {
    event.preventDefault();
    if (form.saving || !note) return;
    if (form.changed) {
      const saved = await form.save();
      if (!saved) return;
      onSaved(saved);
    }
    close();
  };

  if (!shown) return null;
  return html`
    <dialog ref=${dialog} class="om-dialog ak-edit-form" aria-labelledby="edit-title" onClose=${onClose}>
      <form onSubmit=${save}>
        <h1 id="edit-title">Edit card</h1>
        ${note
          ? html`<${NoteFields} form=${form} first=${first} />`
          : html`<p class="om-sr-only" role="status">Loading</p><i class="ak-bone" /><i class="ak-bone" />`}
        <div class="ak-foot">
          <${Trouble} text=${form.trouble} />
          <button type="submit" class="om-btn om-primary" disabled=${!note} aria-busy=${form.saving ? "true" : undefined}>Save card</button>
          <button type="button" class="om-btn" onClick=${close}>Cancel</button>
        </div>
      </form>
    </dialog>
  `;
}
