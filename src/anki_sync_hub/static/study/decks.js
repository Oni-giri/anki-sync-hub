// The decks, and one of them with its cards.
import { Refused } from "./api.js";
import { EditCard } from "./edit.js";
import {
  Link, go, html, many, number, useEffect, useLayoutEffect, useLoad, useRef, useState,
} from "./lib.js";
import { Empty, Icon, Waiting, left, nameOf, useFocus } from "./parts.js";
import { NoCards } from "./today.js";

const PAGE = 50;
const MOST_NEW = 9999;
const SEARCH_AFTER = 250;

const path = (deck) => `/study/decks/${deck.id}`;

function studied(days) {
  if (days === null) return "not studied yet";
  if (days === 0) return "last studied today";
  if (days === 1) return "last studied yesterday";
  return days < 60 ? `last studied ${days} days ago` : `last studied ${Math.round(days / 30.4)} months ago`;
}

// When a card comes back. The server says how many days it takes, or why there is no day.
function comes(when) {
  if (when === "new") return "New";
  if (when === "aside") return "Set aside";
  if (when < 2) return ["Today", "Tomorrow"][when];
  if (when < 30) return `In ${when} days`;
  return when < 365 ? `In ${many(Math.round(when / 30.4), "month")}` : `In ${many(Math.round(when / 365), "year")}`;
}

function pace(fresh, value) {
  if (!fresh) return "You have started every card in this deck.";
  if (!value) return "No new cards for now. Reviews go on.";
  const days = Math.ceil(fresh / value);
  return `You will have started them all in ${days > 60 ? `about ${many(Math.round(days / 30.4), "month")}` : many(days, "day")}.`;
}

// If the element with the focus has gone away, the keyboard would start again at the top.
function useKeepFocus(element, when) {
  useLayoutEffect(() => {
    const active = document.activeElement;
    if (active === document.body || !active.getClientRects().length) element.current?.focus({ preventScroll: true });
  }, [when]);
}

function NewPerDay({ hub, deck, onDeck }) {
  const [value, setValue] = useState(deck.newPerDay);
  const wanted = useRef(value);
  const sending = useRef(false);
  // A quick series of clicks sends the first value and then the last one.
  const set = async (next) => {
    wanted.current = next;
    setValue(next);
    if (sending.current) return;
    sending.current = true;
    try {
      let sent, saved;
      do {
        sent = wanted.current;
        saved = await hub.api.put(`decks/${deck.id}/new-per-day`, { value: sent });
      } while (sent !== wanted.current);
      onDeck(saved.deck);
    } catch (problem) {
      wanted.current = deck.newPerDay;
      setValue(deck.newPerDay);
      hub.say({ text: problem instanceof Refused ? problem.message : "No connection to the hub. Nothing was changed." });
    } finally {
      sending.current = false;
    }
  };
  const typed = (event) => {
    const next = Number.parseInt(event.target.value, 10);
    if (next >= 0) set(Math.min(MOST_NEW, next));
    event.target.value = String(wanted.current);
  };
  const step = (by, label, icon) => html`
    <button type="button" class="om-btn om-icon-btn" aria-label=${label} disabled=${by < 0 ? value < 1 : value >= MOST_NEW}
      onClick=${() => set(wanted.current + by)}><${Icon} name=${icon} /></button>
  `;
  return html`
    <div class="ak-set">
      <div><b id="new-per-day">New cards a day</b><p aria-live="polite">${pace(deck.stages.notStarted, value)}</p></div>
      <div class="ak-step">
        ${step(-1, "Fewer new cards a day", "minus")}
        <input type="text" inputmode="numeric" autocomplete="off" maxlength="4" aria-labelledby="new-per-day" value=${value}
          onChange=${typed} onKeyDown=${(event) => event.key === "Enter" && event.target.blur()} />
        ${step(1, "More new cards a day", "plus")}
      </div>
    </div>
  `;
}

function Cards({ hub, deck }) {
  const [find, setFind] = useState("");
  const [state, setState] = useState({ cards: null, total: 0, search: "", failed: false });
  const [editing, setEditing] = useState(null);
  const run = useRef(0);
  const list = useRef(null);

  const load = async (search, offset) => {
    const mine = ++run.current;
    try {
      const query = new URLSearchParams({ search, offset, limit: PAGE });
      const { cards, total } = await hub.api.get(`decks/${deck.id}/cards?${query}`);
      if (mine !== run.current) return;
      setState((old) => {
        const known = offset ? old.cards : [];
        const ids = new Set(known.map((card) => card.id));
        return { cards: [...known, ...cards.filter((card) => !ids.has(card.id))], next: offset + cards.length, total, search, failed: false };
      });
      // "Show more" goes away with the last card.
      if (offset && offset + cards.length >= total) list.current?.children[offset]?.querySelector("button").focus();
    } catch {
      if (mine === run.current) setState((old) => ({ ...old, failed: true }));
    }
  };
  const search = find.trim();
  useEffect(() => {
    const timer = setTimeout(load, state.cards ? SEARCH_AFTER : 0, search, 0);
    return () => clearTimeout(timer);
  }, [search]);
  useEffect(() => () => run.current++, []);

  const { cards, total, next, failed } = state;
  const saved = (note) => {
    const changed = new Map(note.cards.map((card) => [card.id, card]));
    setState((old) => ({
      ...old,
      cards: old.cards.map((card) => (changed.has(card.id) ? { ...card, lang: undefined, ...changed.get(card.id) } : card)),
    }));
  };
  const more = Math.min(PAGE, total - next);
  return html`
    <div class="ak-find">
      <h3>Cards</h3>
      <label>
        <${Icon} name="search" />
        <input class="om-input" type="search" aria-label="Find a card in this deck" placeholder="Find a card" value=${find}
          maxlength="200" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false"
          onInput=${(event) => setFind(event.target.value)} />
      </label>
    </div>
    <p class="om-sr-only" role="status">${cards && state.search ? `${many(total, "card")} found` : ""}</p>
    <ul class="ak-cards" ref=${list}>
      ${cards?.map((card) => html`
        <li key=${card.id}>
          <button type="button" aria-label=${`Edit ${nameOf(card)}`} onClick=${() => setEditing(card.noteId)}>
            <b lang=${card.lang}>${nameOf(card)}</b><span>${card.back}</span>
            <small data-away=${card.comes === "aside" ? "" : undefined}>${comes(card.comes)}</small>
            <${Icon} name="pencil" size=${15} />
          </button>
        </li>
      `)}
    </ul>
    ${failed
      ? html`<p class="ak-none">The cards could not be loaded. <button type="button" class="om-btn om-sm" onClick=${() => load(search, 0)}>Try again</button></p>`
      : cards && !cards.length && html`<p class="ak-none">No card matches “${state.search}”.</p>`}
    ${!failed && cards && more > 0 && html`
      <div class="ak-more">
        <button type="button" class="om-btn" onClick=${() => load(state.search, next)}>Show ${number(more)} more</button>
        <span>${number(cards.length)} of ${number(total)}</span>
      </div>
    `}
    ${editing && html`<${EditCard} key=${editing} hub=${hub} note=${editing} onSaved=${saved} onClose=${() => setEditing(null)} />`}
  `;
}

function Deck({ hub, load, opened, onChange }) {
  const deck = load.data?.deck;
  const panel = useRef(null);
  useKeepFocus(panel, `${opened} ${Boolean(deck)}`);
  const over = deck?.parents.at(-1);
  const back = html`
    <${Link} class="om-btn om-ghost ak-back" to=${over ? path(over) : "/study/decks"}>
      <${Icon} name="arrow-left" size=${18} />${over ? over.name : "Decks"}
    </${Link}>
  `;
  if (!deck) {
    return html`
      <section class="ak-box ak-deck" ref=${panel} tabindex="-1" aria-label="Deck" aria-busy=${load.error ? undefined : "true"}>
        ${back}
        ${load.error
          ? html`<${Empty} icon="layers" title=${load.error.status === 404 ? "This deck doesn’t exist any more" : "The deck could not be loaded"}
              action=${load.error.status === 404
                ? html`<${Link} class="om-btn" to="/study/decks">All decks</${Link}>`
                : html`<button type="button" class="om-btn" onClick=${load.reload}>Try again</button>`} />`
          : load.stage !== "new" && html`<i class="ak-bone" data-shape="title" /><i class="ak-bone" /><i class="ak-bone" />`}
      </section>
    `;
  }
  const cards = left(deck);
  const { notStarted, growing, knownWell } = deck.stages;
  const stages = [
    ["none", notStarted, "not started", 0],
    ["grow", growing, "growing", 1],
    ["know", knownWell, "known well", 3],
  ];
  const changed = (next) => {
    load.setData({ deck: next });
    onChange();
  };
  return html`
    <section class="ak-box ak-deck" ref=${panel} tabindex="-1" aria-label=${deck.name}>
      ${back}
      <div class="ak-deckhead">
        <div>
          ${over && html`
            <nav class="ak-over-decks" aria-label="Decks above this one">
              ${deck.parents.map((parent) => html`<${Link} key=${parent.id} class="om-link" to=${path(parent)}>${parent.name}</${Link}>`)}
            </nav>
          `}
          <h2>${deck.name}</h2>
          <p>${deck.cards ? `${many(deck.cards, "card")}, ${studied(deck.lastStudied)}` : "No cards"}</p>
        </div>
        ${cards > 0 && html`
          <button type="button" class="om-btn om-primary" onClick=${() => go(`/study/review?deck=${deck.id}`)}>Study ${many(cards, "card")}</button>
        `}
        ${!cards && deck.done > 0 && html`<span class="ak-ok"><${Icon} name="check" />Done for today</span>`}
      </div>
      ${deck.cards > 0 && html`
        <div class="ak-grow">
          <div class="ak-stages" aria-hidden="true">
            ${stages.map(([stage, value]) => value > 0 && html`<i key=${stage} data-stage=${stage} style=${{ flexGrow: value }} />`)}
          </div>
          <ul>
            ${stages.map(([stage, value, label, mark]) => html`
              <li key=${stage} data-stage=${stage}><i class="sprig" data-n=${mark} /><b>${number(value)}</b><span>${label}</span></li>
            `)}
          </ul>
        </div>
      `}
      ${deck.newPerDay !== null && html`<${NewPerDay} hub=${hub} deck=${deck} onDeck=${changed} />`}
      ${deck.subdecks.length > 0 && html`
        <div class="ak-find"><h3>Subdecks</h3></div>
        <ul class="ak-subdecks">
          ${deck.subdecks.map((sub) => html`
            <li key=${sub.id}>
              <${Link} to=${path(sub)}>
                <span><b>${sub.name}</b><small>${many(sub.cards, "card")}</small></span>
                <span><strong>${number(left(sub))}</strong> today</span>
                <${Icon} name="chevron-right" />
              </${Link}>
            </li>
          `)}
        </ul>
      `}
      ${deck.cards > 0
        ? html`<${Cards} hub=${hub} deck=${deck} />`
        : html`<${Empty} icon="layers" title="This deck is empty"
            action=${deck.newPerDay !== null && html`<${Link} class="om-btn" to=${`/study/add?deck=${deck.id}`}>Add a card</${Link}>`} />`}
    </section>
  `;
}

export function Decks({ hub, load, deck }) {
  if (!load.data) return html`<${Waiting} load=${load} />`;
  if (load.data.noCards) return html`<${NoCards} />`;
  return html`<${Lists} hub=${hub} decks=${load.data.decks} opened=${deck} onChange=${load.reload} />`;
}

function Lists({ hub, decks, opened, onChange }) {
  // A wide window always shows a deck.
  const shown = opened ?? decks[0].id;
  const load = useLoad(() => hub.api.get(`decks/${shown}`), shown);
  const main = useFocus("here");
  useKeepFocus(main, opened);
  const top = load.data?.deck.parents[0]?.id ?? shown;
  return html`
    <main class="ak-page ak-two" data-open=${String(opened !== null)} ref=${main} tabindex="-1" aria-label="Decks">
      <section class="ak-list">
        <h1>Decks</h1>
        <ul>
          ${decks.map((known) => html`
            <li key=${known.id}>
              <${Link} to=${path(known)} aria-current=${known.id === top ? "true" : undefined}>
                <span><b>${known.name}</b><small>${many(known.cards, "card")}</small></span>
                <strong>${left(known) ? number(left(known)) : known.cards ? "Done" : ""}</strong><em>${left(known) ? "today" : ""}</em>
                <${Icon} name="chevron-right" />
              </${Link}>
            </li>
          `)}
        </ul>
      </section>
      <${Deck} key=${shown} hub=${hub} load=${load} opened=${opened !== null} onChange=${onChange} />
    </main>
  `;
}
