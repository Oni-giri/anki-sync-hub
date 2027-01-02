// The review: one card, its answer, and how well you knew it.
import { NoAnswer, Refused } from "./api.js";
import { Card, playSounds, shortFront } from "./card.js";
import { EditCard } from "./edit.js";
import {
  go, html, many, pause, takesKeys, takesText, useEffect, useRef, useState, waitFor,
} from "./lib.js";
import { ANSWERS, Empty, Icon, Mix, Waiting, left, useFocus } from "./parts.js";

// The pressed answer shows for a moment before the next card comes.
const SHOW_ANSWER_MS = 380;
// The answers appear where "Show answer" was. A double click must not choose one.
const SETTLE_MS = 300;

// An answer that the server has not confirmed yet. It stays over a reload or a new sign-in.
const UNSAVED = "study-unsaved-answer";
const readUnsaved = (account) => {
  try {
    const answer = JSON.parse(sessionStorage.getItem(UNSAVED));
    return answer?.account === account ? answer : null;
  } catch {
    return null;
  }
};
const keepUnsaved = (answer) => {
  try {
    if (answer) sessionStorage.setItem(UNSAVED, JSON.stringify(answer));
    else sessionStorage.removeItem(UNSAVED);
  } catch {
    // Then it only lasts as long as the page.
  }
};

// When this review began, by the server's clock. A review of all decks is the whole day.
const BEGAN = "study-began";
function began(account, deck, turn) {
  if (!deck) return turn.dayStart;
  const mine = `${account} ${deck}`;
  try {
    const [whose, at] = (sessionStorage.getItem(BEGAN) ?? "").split("|");
    if (whose === mine && Number(at) >= turn.dayStart) return Number(at);
    sessionStorage.setItem(BEGAN, `${mine}|${turn.now}`);
  } catch {
    // Then the end shows the whole day of this deck.
    return turn.dayStart;
  }
  return turn.now;
}
const forgetBegan = () => {
  try {
    sessionStorage.removeItem(BEGAN);
  } catch {
    // It was never kept.
  }
};

const ROOTS = {
  0: ["M5 24.5h18"],
  1: ["M14 24v-7"],
  2: ["M14 24V12"],
  3: ["M14 24V8"],
};
const LEAVES = {
  1: ["M14 17.5c1 -1 5 -1.5 7 -6 -4.5 -0.6 -7.6 1.4 -7 6z"],
  2: [
    "M14 18.5c-1 -1 -5 -1.5 -7 -6 4.5 -0.6 7.6 1.4 7 6z",
    "M14 13.5c1.05 -1.05 5.25 -1.575 7.35 -6.3 -4.725 -0.63 -7.98 1.47 -7.35 6.3z",
  ],
  3: [
    "M14 20.5c0.95 -0.95 4.75 -1.425 6.65 -5.7 -4.275 -0.57 -7.22 1.33 -6.65 5.7z",
    "M14 16.5c-1.05 -1.05 -5.25 -1.575 -7.35 -6.3 4.725 -0.63 7.98 1.47 7.35 6.3z",
    "M14 10.5c1.05 -1.05 5.25 -1.575 7.35 -6.3 -4.725 -0.63 -7.98 1.47 -7.35 6.3z",
    "M14 8.8c-0.8 -0.8 -4 -1.2 -5.6 -4.8 3.6 -0.48 6.08 1.12 5.6 4.8z",
  ],
};

function Mark({ index }) {
  return html`
    <svg class="mark" viewBox="0 0 28 28" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M5 24.5h18" opacity=".32" />
      ${index === 0 && html`<ellipse cx="14" cy="20.6" rx="3.6" ry="2.7" fill="currentColor" stroke="none" />`}
      ${index > 0 && html`<path d=${ROOTS[index][0]} />`}
      ${LEAVES[index]?.map((leaf) => html`<path key=${leaf} d=${leaf} fill="currentColor" stroke="none" />`)}
    </svg>
  `;
}

const spoken = (time) =>
  time.replace(/^Under /, "under ").replace(/\bmin$/, time.startsWith("1 ") ? "minute" : "minutes");

// What happens to the card that was just answered.
function goodbye(answered, rating, next) {
  if (next.state !== "card") return "";
  if (next.card.id === answered.id) return "This is the last card, so it’s back already.";
  const name = shortFront(answered);
  return `${name ? `“${name}”` : "That card"} comes back in ${spoken(answered.times[rating - 1])}.`;
}

export function Review({ hub, deck }) {
  const { api, say } = hub;
  const query = deck ? `?deck=${deck}` : "";
  const [turn, setTurn] = useState(null);
  const [open, setOpen] = useState(false);
  // The answer on its way: `failed` once the server has not confirmed it.
  const [sending, setSending] = useState(null);
  const [last, setLast] = useState("");
  const [error, setError] = useState(null);
  const [stage, setStage] = useState("new");
  const [editing, setEditing] = useState(null);
  const [edits, setEdits] = useState(0);
  const shownAt = useRef(0);
  const openedAt = useRef(0);
  const busy = useRef(false);

  const show = (next, { opened = false, text = "", quiet = false } = {}) => {
    shownAt.current = performance.now();
    openedAt.current = opened ? shownAt.current : 0;
    const since = began(api.id, deck, next);
    if (next.state === "finished") {
      forgetBegan();
      go(`/study/done?since=${since}${deck ? `&deck=${deck}` : ""}`, { replace: true });
      return;
    }
    setTurn(next);
    setOpen(opened);
    setSending(null);
    setLast(text);
    setError(null);
    if (next.state === "card") {
      const { card } = next;
      if (card.autoplay && !quiet) playSounds(card[opened ? "back" : "front"].audio);
    } else {
      playSounds([]);
      // Nothing is left now, so the answers can go to the other devices. That ends undo.
      if (next.unsent) {
        api.post("sync").then(({ unsent }) => {
          if (!unsent) setTurn((old) => (old === next ? { ...old, undo: null } : old));
        }, () => {});
      }
    }
  };

  const load = async () => {
    setError(null);
    setSending(null);
    setStage("new");
    const timers = [setTimeout(setStage, 300, "slow"), setTimeout(setStage, 2500, "long")];
    try {
      show(await api.get(`next${query}`));
    } catch (problem) {
      if (problem instanceof NoAnswer || problem instanceof Refused) setError(problem);
    } finally {
      timers.forEach(clearTimeout);
    }
  };

  const send = async (answer) => {
    busy.current = true;
    setSending({ ...answer, failed: false });
    keepUnsaved(answer);
    const { account: _account, front: _front, deck: from, ...body } = answer;
    const answered = turn?.card?.id === answer.cardId ? turn.card : null;
    // An answer from before can belong to another deck than the one that is open now.
    const next = (found, options) => (from === (deck ?? null) ? show(found, options) : load());
    try {
      const [found] = await Promise.all([
        api.post(`answers${from ? `?deck=${from}` : ""}`, body),
        pause(SHOW_ANSWER_MS),
      ]);
      keepUnsaved(null);
      next(found, { text: answered ? goodbye(answered, answer.rating, found) : "" });
    } catch (problem) {
      if (problem instanceof Refused && problem.status === 409) {
        keepUnsaved(null);
        next(problem.body);
        say({ text: problem.message });
      } else {
        setSending({ ...answer, failed: true });
      }
    } finally {
      busy.current = false;
    }
  };

  useEffect(() => {
    // The server still expects this answer, so it goes first. Another card would take its place.
    const unsaved = readUnsaved(api.id);
    if (unsaved) setSending({ ...unsaved, failed: true, found: true });
    else load();
    // Leaving the review sends the answers, also if the tab is closed or the phone is locked.
    const leave = () => {
      if (document.visibilityState === "hidden") api.post("sync", undefined, { keepalive: true }).catch(() => {});
    };
    document.addEventListener("visibilitychange", leave);
    return () => {
      document.removeEventListener("visibilitychange", leave);
      playSounds([]);
      api.post("sync", undefined, { keepalive: true }).catch(() => {});
    };
  }, [api, deck]);

  // Cards that come back later come by themselves.
  useEffect(() => {
    if (turn?.state !== "waiting") return undefined;
    const left = turn.nextAt * 1000 - Date.now();
    const timer = setTimeout(() => {
      if (Date.now() >= turn.nextAt * 1000) load();
      else setTurn((old) => ({ ...old }));
    }, Math.min(30000, Math.max(1000, left + 200)));
    return () => clearTimeout(timer);
  }, [turn]);

  const card = turn?.card;
  const reveal = () => {
    if (!card || open) return;
    openedAt.current = performance.now();
    setOpen(true);
    if (card.autoplay) playSounds(card.back.audio);
  };
  const answer = (rating) => {
    if (!card || !open || sending || busy.current) return;
    send({
      account: api.id,
      deck: deck ?? null,
      front: shortFront(card),
      answerId: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`,
      cardId: card.id,
      reps: card.reps,
      rating,
      takenMs: Math.min(86400000, Math.round(performance.now() - shownAt.current)),
    });
  };
  const undo = async () => {
    if (!turn?.undo || sending || busy.current) return;
    busy.current = true;
    try {
      show(await api.post(`undo${query}`, { answerId: turn.undo.answerId }), { opened: true });
    } catch (problem) {
      say({ text: problem instanceof Refused ? problem.message : "No connection to the hub. Nothing was undone." });
      if (problem instanceof Refused) setTurn((old) => ({ ...old, undo: null }));
    } finally {
      busy.current = false;
    }
  };

  // The same card with its new text. Undo is over, because an edit is sent at once.
  const edited = async () => {
    try {
      const next = await api.get(`next${query}`);
      const same = next.card?.id === card.id;
      show(next, { opened: same && open, text: last, quiet: same });
      setEdits((count) => count + 1);
    } catch {
      say({ text: "Saved. No connection to the hub, so the card still shows its old text." });
    }
  };

  const keys = (event) => {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    if (takesText(event.target) || document.querySelector("dialog[open]")) return;
    const rating = "1234".indexOf(event.key) + 1;
    const press = event.key === " " || event.key === "Enter";
    // A key that is held down must not answer the next cards.
    if (event.repeat && (rating || press)) {
      event.preventDefault();
    } else if (rating && event.key) {
      event.preventDefault();
      answer(rating);
    } else if (press && !open && !takesKeys(event.target)) {
      event.preventDefault();
      reveal();
    }
  };
  const latestKeys = useRef(keys);
  latestKeys.current = keys;
  useEffect(() => {
    const listen = (event) => latestKeys.current(event);
    addEventListener("keydown", listen);
    return () => removeEventListener("keydown", listen);
  }, []);

  const main = useFocus(`${card?.id} ${card?.reps} ${open} ${turn?.state} ${edits}`);

  const lost = sending?.failed && html`
    <div class="ak-lost" role="alert">
      <p><b>Your answer isn’t saved yet.</b> ${sending.found
        ? `${ANSWERS[sending.rating - 1].name}${sending.front ? ` for “${sending.front}”` : ""}, from before.`
        : "Check that this device is online."}</p>
      ${sending.found && html`<button type="button" class="om-btn" onClick=${() => {
        keepUnsaved(null);
        load();
      }}>Forget it</button>`}
      <button type="button" class="om-btn om-primary" ref=${main} onClick=${() => {
        const { failed: _failed, found: _found, ...again } = sending;
        send(again);
      }}>Try again</button>
    </div>
  `;
  if (!turn) {
    if (lost) return html`<main class="ak-study" aria-label="Review"><div class="ak-over">${lost}</div></main>`;
    return html`<${Waiting} load=${{ error, stage, reload: load }}>
      <i class="ak-bone" data-shape="card" />
    </${Waiting}>`;
  }
  const counts = turn.counts;
  const undoName = turn.undo && ANSWERS[turn.undo.rating - 1].name.toLowerCase();
  const top = html`
    <div class="study-top">
      <button type="button" class="om-btn om-ghost om-icon-btn" aria-label="Stop here, your answers are kept"
        onClick=${() => go("/study")}><${Icon} name="x" size=${18} /></button>
      <b>${card ? card.deckName.replaceAll("::", " › ") : "Review"}</b>
      <${Mix} counts=${counts} done=${counts.done} />
      <span>${many(left(counts), "card").replace(/ cards?$/, "")} left</span>
      <button type="button" class="om-btn om-sm" disabled=${!turn.undo || Boolean(sending)} onClick=${undo}>
        ${undoName ? `Undo ${undoName}` : "Undo"}
      </button>
    </div>
  `;

  if (!card) {
    return html`
      <main class="ak-study" aria-label="Review">
        ${top}
        <div class="ak-over">
          <${Empty} icon="clock"
            title=${`${many(turn.nextCards, "card")} ${turn.nextCards === 1 ? "comes" : "come"} back in ${waitFor(turn.nextAt)}`}
            action=${html`<button type="button" class="om-btn om-primary" ref=${lost ? undefined : main}
              onClick=${() => go("/study")}>Back to today</button>`}>
            <p>You don’t have to wait here. They also come back by themselves.</p>
          </${Empty}>
          ${lost}
        </div>
      </main>
    `;
  }

  const state = (rating) => (!sending ? "rest" : sending.rating === rating ? "picked" : "away");
  const click = (rating) => (event) => {
    // A key has no click count.
    if (event.detail && performance.now() - openedAt.current < SETTLE_MS) return;
    answer(rating);
  };
  return html`
    <main class="ak-study" aria-label="Review">
      ${top}
      <div class="stack">
        <${Card} key=${`${card.id} ${card.reps} ${edits}`} face=${card} open=${open} media=${api.media}
          arriving=${turn.gettingMedia !== undefined} onKey=${keys} onFocus=${() => main.current?.focus({ preventScroll: true })}>
          <button type="button" class="om-btn om-ghost om-icon-btn ak-edit" aria-label="Edit this card"
            disabled=${Boolean(sending)} onClick=${() => setEditing(card.noteId)}><${Icon} name="pencil" /></button>
        </${Card}>
      </div>
      ${editing && html`<${EditCard} key=${editing} hub=${hub} note=${editing} onSaved=${edited} onClose=${() => setEditing(null)} />`}
      <div class="reply">
        ${lost || (open
          ? html`
              <div key="keys" class="ans" role="group" aria-label="How well did you know it?">
                ${ANSWERS.map(
                  ({ rating, name, tone }, index) => html`
                    <button key=${rating} type="button" data-tone=${tone} data-state=${state(rating)}
                      aria-disabled=${sending ? "true" : undefined}
                      ref=${rating === 3 ? main : undefined} onClick=${click(rating)}>
                      <${Mark} index=${index} /><b>${name}</b><span>${card.times[index]}</span>
                      <small aria-hidden="true">${rating}</small>
                    </button>
                  `,
                )}
              </div>
            `
          : html`
              <div key="ask" class="show">
                <button type="button" class="om-btn om-primary" ref=${main} onClick=${reveal}>
                  Show answer <kbd class="om-kbd ak-wide">Space</kbd>
                </button>
                <p aria-live="polite">${last}</p>
              </div>
            `)}
      </div>
    </main>
  `;
}
