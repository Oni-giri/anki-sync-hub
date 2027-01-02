// Cards that are forgotten again and again. Each one is rewritten, set aside, or left as it is.
import { Refused } from "./api.js";
import { NoteFields, Trouble, useNote } from "./edit.js";
import { Link, go, html, many, number, useEffect, useLoad, useRef, useState } from "./lib.js";
import { ANSWERS, Icon, NoCards, Sprig, Waiting, nameOf, useFocus, useKeepFocus } from "./parts.js";

const path = (card) => `/study/slipping/${card.id}`;
const deckOf = (card) => card.deckName.replaceAll("::", " › ");
const forgotten = (card) => (card.paused ? "Paused by Anki" : `Forgotten ${many(card.lapses, "time")}`);

// What was done since the app was opened, for each account.
const sorted = new Map();

export function SlippingNote({ count }) {
  return count > 0 && html`
    <${Link} class="ak-note" to="/study/slipping">
      <${Sprig} rating=${1} tone="red" />
      <span><b>${many(count, "card")} ${count === 1 ? "keeps" : "keep"} slipping</b><small>Rewriting a card usually helps more than another try.</small></span>
      <${Icon} name="chevron-right" />
    </${Link}>
  `;
}

function Past({ answers }) {
  if (!answers.length) return null;
  const known = answers.map((rating) => ANSWERS[rating - 1]);
  return html`
    <div class="ak-past">
      <span>${answers.length === 10 ? "Last ten answers" : "Answers so far"}</span>
      <div role="img" aria-label=${`Oldest first: ${known.map(({ name }) => name).join(", ")}`}>
        ${known.map(({ rating, tone, name }, index) => html`
          <i key=${index} data-tone=${tone}><${Sprig} rating=${rating} /><span class="ak-tip" data-side="mid">${name}</span></i>
        `)}
      </div>
    </div>
  `;
}

function Fix({ hub, card, opened, onSettled }) {
  const form = useNote(hub, card.noteId);
  const [busy, setBusy] = useState(false);
  const panel = useRef(null);
  useKeepFocus(panel, `${opened} ${Boolean(form.note)}`);
  const run = async (work) => {
    if (busy || form.saving) return;
    setBusy(true);
    form.setTrouble("");
    try {
      await work();
    } catch (problem) {
      form.setTrouble(problem instanceof Refused ? problem.message : "No connection to the hub. Nothing was changed.");
    } finally {
      setBusy(false);
    }
  };
  const act = (action) => hub.api.post(`slipping/${card.id}`, { action });
  const settle = (action, how, undo) => () => run(async () => onSettled(await act(action), { card, how, ...undo }));
  const save = (event) => {
    event.preventDefault();
    if (!form.changed) return;
    run(async () => {
      const before = Object.fromEntries(
        form.note.fields.filter(({ name }) => name in form.fields).map(({ name, value }) => [name, value]),
      );
      const saved = await form.save();
      if (!saved) return;
      const list = await act(card.paused ? "bring-back" : "leave");
      const now = saved.cards.find(({ id }) => id === card.id);
      onSettled(list, { card: { ...card, lang: undefined, ...now }, how: "Rewritten", word: "Undo", action: card.paused ? "set-aside" : "undo-leave", before });
    });
  };
  return html`
    <form class="ak-box ak-deck" ref=${panel} tabindex="-1" aria-label="Rewrite this card" onSubmit=${save}>
      <${Link} class="om-btn om-ghost ak-back" to="/study/slipping"><${Icon} name="arrow-left" size=${18} />Slipping</${Link}>
      <div class="ak-deckhead"><div>
        <h2 lang=${card.lang}>${nameOf(card)}</h2>
        <p>${card.paused ? `Paused by Anki after ${many(card.lapses, "time")} forgotten` : forgotten(card)} · ${deckOf(card)}</p>
      </div></div>
      <${Past} answers=${card.answers} />
      <div class="ak-form">
        ${form.note
          ? html`<${NoteFields} form=${form} />`
          : form.load.error
            ? html`<p class="ak-none">The text could not be loaded. <button type="button" class="om-btn om-sm" onClick=${form.load.reload}>Try again</button></p>`
            : form.load.stage !== "new" && html`<i class="ak-bone" /><i class="ak-bone" />`}
        <div class="ak-foot">
          <${Trouble} text=${form.trouble} />
          <button type="submit" class="om-btn om-primary" disabled=${!form.changed} aria-busy=${busy ? "true" : undefined}>
            ${card.paused ? "Save and bring back" : "Save card"}
          </button>
          ${card.paused
            ? html`<button type="button" class="om-btn" onClick=${settle("bring-back", "Brought back", { word: "Set aside", action: "set-aside" })}>Bring back</button>`
            : html`<button type="button" class="om-btn" onClick=${settle("set-aside", "Set aside", { word: "Bring back", action: "bring-back" })}>Set it aside</button>`}
          <button type="button" class="om-btn om-ghost" onClick=${settle("leave", "Left as it is", { word: "Undo", action: "undo-leave" })}>Leave it as it is</button>
        </div>
        <p class="ak-aside">${card.paused
          ? "Anki stopped asking this card, because it was forgotten so often."
          : "A card you set aside is not asked again until you bring it back."}</p>
      </div>
    </form>
  `;
}

export function Slipping({ hub, card: asked }) {
  const load = useLoad(() => hub.api.get("slipping"), "slipping");
  if (!load.data) return html`<${Waiting} load=${load} />`;
  if (load.data.noCards) return html`<${NoCards} />`;
  return html`<${Lists} hub=${hub} load=${load} asked=${asked} />`;
}

function Lists({ hub, load, asked }) {
  const { cards, slipping } = load.data;
  const main = useFocus("here");
  const head = useRef(null);
  useKeepFocus(head, `${asked} ${cards.length}`);
  const [done, setDone] = useState(() => sorted.get(hub.api.id) ?? []);
  const keep = (next) => {
    sorted.set(hub.api.id, next);
    setDone(next);
  };
  // A wide window always shows a card.
  const open = cards.find((card) => card.id === asked) ?? (asked === null ? cards[0] : undefined);
  useEffect(() => {
    // The card of an old address may be sorted out by now.
    if (asked !== null && !open) go("/study/slipping", { replace: true });
  }, [asked, open]);

  const settled = (list, entry) => {
    load.setData(list);
    keep([entry, ...done.filter(({ card }) => card.id !== entry.card.id)]);
    go("/study/slipping", { replace: true });
    head.current?.focus({ preventScroll: true });
  };
  const undo = (entry) => async () => {
    try {
      if (entry.before) {
        const { note } = await hub.api.get(`notes/${entry.card.noteId}`);
        await hub.api.patch(`notes/${entry.card.noteId}`, { mod: note.mod, fields: entry.before });
      }
      load.setData(await hub.api.post(`slipping/${entry.card.id}`, { action: entry.action }));
      const rest = done.filter((other) => other !== entry);
      // A card that Anki had paused is paused again, and can still be brought back from here.
      keep(entry.action === "set-aside" ? [{ card: entry.card, how: "Set aside", word: "Bring back", action: "bring-back" }, ...rest] : rest);
      head.current?.focus({ preventScroll: true });
    } catch (problem) {
      hub.say({ text: problem instanceof Refused ? problem.message : "No connection to the hub. Nothing was undone." });
    }
  };
  return html`
    <main class="ak-page ak-two ak-fix" data-open=${String(asked !== null && Boolean(open))} ref=${main} tabindex="-1" aria-label="Slipping">
      <section class="ak-list">
        <h1 ref=${head} tabindex="-1">Slipping</h1>
        <p>${cards.length
          ? "A shorter answer or a hint usually helps more than another try."
          : "Nothing is slipping. A card shows up here once you have forgotten it five times."}</p>
        <ul>
          ${cards.map((card) => html`
            <li key=${card.id}>
              <${Link} to=${path(card)} aria-current=${card === open ? "true" : undefined}>
                <span><b lang=${card.lang}>${nameOf(card)}</b><small>${deckOf(card)}</small></span>
                <em>${forgotten(card)}</em>
                <${Icon} name="chevron-right" />
              </${Link}>
            </li>
          `)}
        </ul>
        ${slipping > cards.length && html`<p>These are the ${number(cards.length)} that were forgotten most, of ${number(slipping)}.</p>`}
        ${done.length > 0 && html`
          <h2>Sorted out</h2>
          <ul class="ak-sorted">
            ${done.map((entry) => html`
              <li key=${entry.card.id}>
                <div><b lang=${entry.card.lang}>${nameOf(entry.card)}</b><small>${entry.how}</small></div>
                <button type="button" class="om-btn om-sm" aria-label=${`${entry.word}: ${nameOf(entry.card)}`} onClick=${undo(entry)}>${entry.word}</button>
              </li>
            `)}
          </ul>
        `}
      </section>
      ${open && html`<${Fix} key=${open.id} hub=${hub} card=${open} opened=${asked !== null} onSettled=${settled} />`}
    </main>
  `;
}
