// The window that changes the text of a card.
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

export function EditCard({ hub, note: id, onSaved, onClose }) {
  const dialog = useRef(null);
  const first = useRef(null);
  const load = useLoad(() => hub.api.get(`notes/${id}`), id);
  // How the card was read, and only the fields that were touched since.
  const [note, setNote] = useState(null);
  const [draft, setDraft] = useState({});
  const [saving, setSaving] = useState(false);
  const [trouble, setTrouble] = useState("");

  useEffect(() => {
    if (load.data) setNote(load.data.note);
  }, [load.data]);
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
    if (saving || !note) return;
    const fields = Object.fromEntries(
      note.fields.filter(({ name, value }) => name in draft && draft[name] !== value).map(({ name }) => [name, draft[name]]),
    );
    if (!Object.keys(fields).length) {
      close();
      return;
    }
    setSaving(true);
    setTrouble("");
    try {
      const { note: saved } = await hub.api.patch(`notes/${id}`, { mod: note.mod, fields });
      onSaved(saved);
      close();
    } catch (problem) {
      const now = problem instanceof Refused && problem.body.note;
      if (now) {
        // What was typed here stays, unless that field is of another kind now.
        const kind = new Map(note.fields.map((field) => [field.name, field.formatted]));
        setDraft((old) => Object.fromEntries(
          now.fields.filter(({ name, formatted }) => name in old && kind.get(name) === formatted).map(({ name }) => [name, old[name]]),
        ));
        setNote(now);
        setTrouble("This card was changed on another device. Look at it again before you save it.");
      } else {
        setTrouble(problem instanceof Refused ? problem.message : "No connection to the hub. Your text is still here.");
      }
    } finally {
      setSaving(false);
    }
  };

  if (!shown) return null;
  return html`
    <dialog ref=${dialog} class="om-dialog ak-edit-form" aria-labelledby="edit-title" onClose=${onClose}>
      <form onSubmit=${save}>
        <h1 id="edit-title">Edit card</h1>
        ${note
          ? note.fields.map((field, index) => {
              const { name, value, formatted, lang } = field;
              const text = draft[name] ?? value;
              const field_id = `edit-${index}`;
              return html`
                <div key=${name} class="om-field">
                  <label for=${field_id}>${name}</label>
                  <textarea id=${field_id} class="om-input" ref=${index ? undefined : first} name=${name} value=${text}
                    lang=${lang} rows=${rows(text, index ? 2 : 1)} required=${!index && Boolean(value.trim())} maxlength="100000"
                    data-code=${formatted ? "" : undefined} spellcheck=${formatted ? "false" : undefined}
                    aria-describedby=${formatted ? `${field_id}-about` : undefined}
                    onInput=${(event) => setDraft((old) => ({ ...old, [name]: event.target.value }))} />
                  ${formatted && html`<p id=${`${field_id}-about`} class="ak-aside">This field has formatting.</p>`}
                  ${!formatted && index === 1 && html`<${LongAnswer} text=${text} />`}
                </div>
              `;
            })
          : html`<p class="om-sr-only" role="status">Loading</p><i class="ak-bone" /><i class="ak-bone" />`}
        <div class="ak-foot">
          ${trouble && html`<p class="ak-trouble" data-tone="red" role="alert">${trouble}</p>`}
          <button type="submit" class="om-btn om-primary" disabled=${!note} aria-busy=${saving ? "true" : undefined}>Save card</button>
          <button type="button" class="om-btn" onClick=${close}>Cancel</button>
        </div>
      </form>
    </dialog>
  `;
}
