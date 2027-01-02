// A new card, with a preview of how it will look.
import { Refused } from "./api.js";
import { Card } from "./card.js";
import { LongAnswer } from "./edit.js";
import { html, many, store, stored, useEffect, useLoad, useRef, useState } from "./lib.js";
import { Icon, Waiting, useFocus } from "./parts.js";
import { NoCards } from "./today.js";

const EMPTY = { front: "", back: "", example: "" };
const PREVIEW_AFTER = 150;
const DUPLICATE_AFTER = 300;
// What is typed stays while the app is open, also on the other screens.
let kept = EMPTY;

const filled = (text) => Boolean(text.trim());

// Asks again after a short rest in typing, and only the last answer counts.
function useLatest(ask, after, when) {
  const [answer, setAnswer] = useState(null);
  useEffect(() => {
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const found = await ask();
        if (current) setAnswer(found);
      } catch {
        // The old answer stays. Adding says what is wrong.
      }
    }, answer ? after : 0);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, when);
  return answer;
}

function Preview({ hub, draft, both }) {
  const [swapped, setSwapped] = useState(false);
  const shown = {
    front: filled(draft.front) ? draft.front : "Front",
    back: filled(draft.back) ? draft.back : "Back",
    example: draft.example,
    both,
  };
  const found = useLatest(() => hub.api.post("preview", shown), PREVIEW_AFTER, Object.values(shown));
  const cards = found?.cards ?? [];
  const index = swapped && cards.length > 1 ? 1 : 0;
  return html`
    <section class="ak-preview" aria-label="Preview">
      <div class="ak-prevhead">
        <h2>Preview</h2>
        ${cards.length > 1 && html`
          <span>Card ${index + 1} of 2</span>
          <button type="button" class="om-btn om-sm" onClick=${() => setSwapped(!swapped)}><${Icon} name="arrow-up-down" size=${15} />Other way</button>
        `}
      </div>
      <div class="stack">${cards[index] && html`<${Card} key=${`${index} ${cards[index].kind}`} face=${cards[index]} open media=${hub.api.media}
        onKey=${() => {}} onFocus=${() => {}} />`}</div>
    </section>
  `;
}

export function Add({ hub, deck: asked }) {
  const load = useLoad(() => hub.api.get("adding"), "adding");
  if (!load.data) return html`<${Waiting} load=${load} />`;
  if (load.data.noCards) return html`<${NoCards} />`;
  return html`<${Form} hub=${hub} options=${load.data} asked=${asked} />`;
}

function Form({ hub, options, asked }) {
  const { decks, oneWay, bothWays } = options;
  const place = `study-add-deck-${hub.api.id}`;
  const [deck, setDeck] = useState(() => {
    const known = (id) => decks.some((each) => each.id === id);
    return [asked, Number(stored(place))].find(known) ?? decks[0].id;
  });
  const [wantsBoth, setWantsBoth] = useState(() => stored("study-add-both") === "yes");
  const both = wantsBoth ? !bothWays : Boolean(oneWay && !bothWays);
  const [draft, setDraft] = useState(kept);
  const [today, setToday] = useState(options.addedToday);
  const [added, setAdded] = useState(null);
  const [trouble, setTrouble] = useState("");
  const [busy, setBusy] = useState(false);
  // The name of a request that may have arrived. Another text makes it another card.
  const name = useRef(null);
  const back = useRef(null);
  // A phone would open its keyboard over the page.
  const typing = matchMedia("(pointer: fine)").matches;
  const main = useFocus(typing ? "" : "here");
  const front = useRef(null);
  useEffect(() => {
    if (typing) front.current.focus();
  }, []);

  const change = (next) => {
    kept = next;
    name.current = null;
    setDraft(next);
  };
  const set = (field) => (event) => {
    change({ ...draft, [field]: event.target.value });
    setAdded(null);
    setTrouble("");
  };
  const ways = (value) => () => {
    store("study-add-both", value ? "yes" : null);
    name.current = null;
    setWantsBoth(value);
  };
  const chooseDeck = (event) => {
    name.current = null;
    setDeck(Number(event.target.value));
    store(place, event.target.value);
  };
  const already = useLatest(
    async () => (filled(draft.front) ? hub.api.get(`duplicate?${new URLSearchParams({ front: draft.front.slice(0, 500) })}`) : { deck: null }),
    DUPLICATE_AFTER, [draft.front, added],
  );

  const run = async (work, lost) => {
    if (busy) return;
    setBusy(true);
    setTrouble("");
    try {
      await work();
      front.current.focus();
    } catch (problem) {
      setTrouble(problem instanceof Refused ? problem.message : lost);
    } finally {
      setBusy(false);
    }
  };
  const ready = filled(draft.front) && filled(draft.back) && !(both ? bothWays : oneWay);
  const add = () => run(async () => {
    name.current ??= crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;
    const { note, addedToday } = await hub.api.post("notes", { ...draft, both, deckId: deck, addId: name.current });
    setToday(addedToday);
    setAdded({ ...note, draft });
    change(EMPTY);
  }, "No connection to the hub. Your card is still here.");
  const undo = () => run(async () => {
    setToday((await hub.api.remove(`notes/${added.id}`)).addedToday);
    setAdded(null);
    change(added.draft);
  }, "No connection to the hub. Nothing was undone.");

  // Enter goes from Front to Back, and then adds. Shift Enter makes a new line. An Enter that
  // finishes Japanese input does nothing.
  const keys = (event) => {
    if (event.key !== "Enter" || event.isComposing || event.keyCode === 229) return;
    if (!event.target.matches("input, textarea") || (event.shiftKey && event.target.matches("textarea"))) return;
    event.preventDefault();
    if (event.repeat) return;
    if (!filled(draft.front)) front.current.focus();
    else if (!filled(draft.back)) back.current.focus();
    else if (event.target === front.current && !(event.metaKey || event.ctrlKey)) back.current.focus();
    else if (ready) add();
  };

  const submit = (event) => {
    event.preventDefault();
    if (ready) add();
  };
  const reason = (wantsBoth ? bothWays : oneWay) ?? oneWay ?? bothWays;
  return html`
    <main class="ak-page ak-add" ref=${main} tabindex="-1" aria-label="Add a card">
      <form class="ak-form" onSubmit=${submit} onKeyDown=${keys}>
        <h1>Add a card</h1>
        <div class="ak-pair">
          <div class="om-field">
            <label for="add-deck">Deck</label>
            <select class="om-input" id="add-deck" value=${deck} onChange=${chooseDeck}>
              ${decks.map((each) => html`<option key=${each.id} value=${each.id}>${each.name.replaceAll("::", " › ")}</option>`)}
            </select>
          </div>
          <div class="om-field">
            <span class="ak-lab" id="add-ways">Ask it</span>
            <div class="om-tabs om-segmented ak-seg" role="group" aria-labelledby="add-ways">
              <button type="button" class="om-tab" aria-pressed=${String(!both)} disabled=${Boolean(oneWay)} onClick=${ways(false)}>One way</button>
              <button type="button" class="om-tab" aria-pressed=${String(both)} disabled=${Boolean(bothWays)} onClick=${ways(true)}>Both ways</button>
            </div>
          </div>
        </div>
        ${reason && html`<p class="ak-hint" data-tone="amber"><${Icon} name="circle-alert" />${oneWay && bothWays ? "" : `${oneWay ? "One way" : "Both ways"} is off. `}${reason}</p>`}
        <div class="om-field">
          <label for="add-front">Front</label>
          <input class="om-input" id="add-front" ref=${front} value=${draft.front} onInput=${set("front")} autocomplete="off" enterkeyhint="next" />
        </div>
        ${already?.deck && filled(draft.front) && html`
          <p class="ak-hint" data-tone="amber" role="status"><${Icon} name="circle-alert" />You already have this card in ${already.deck.replaceAll("::", " › ")}.</p>
        `}
        <div class="om-field">
          <label for="add-back">Back</label>
          <textarea class="om-input" id="add-back" ref=${back} rows="2" value=${draft.back} onInput=${set("back")} enterkeyhint="done"
            placeholder="Shift Enter for a new line" />
        </div>
        <${LongAnswer} text=${draft.back} advice="Could this be two cards?" />
        <div class="om-field">
          <label for="add-example">Example, optional</label>
          <input class="om-input" id="add-example" value=${draft.example} onInput=${set("example")} autocomplete="off" enterkeyhint="done" />
        </div>
        <div class="ak-foot">
          <button type="submit" class="om-btn om-primary" disabled=${!ready} aria-busy=${busy ? "true" : undefined}>
            ${both ? "Add 2 cards" : "Add card"}<kbd class="om-kbd ak-wide">Enter</kbd>
          </button>
          <p aria-live="polite">${added ? `“${added.front}” added. ${today} today.` : `${many(today, "card")} added today`}</p>
          ${added && html`<button type="button" class="om-btn om-ghost" onClick=${undo}>Undo</button>`}
          ${trouble && html`<p class="ak-trouble" data-tone="red" role="alert">${trouble}</p>`}
        </div>
      </form>
      <${Preview} hub=${hub} draft=${draft} both=${both} />
    </main>
  `;
}
