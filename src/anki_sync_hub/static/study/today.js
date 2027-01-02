// What is due today, and how it goes.
import { dayName, go, html, many, number, percent, takesKeys, useEffect, useRef, waitFor } from "./lib.js";
import { Empty, Icon, Mix, Waiting, left, useFocus } from "./parts.js";

const PLACES = { 0: "left today", 1: "tomorrow" };
const review = (deck) => (deck ? `/study/review?deck=${deck}` : "/study/review");

function when(today) {
  const { ahead, waiting, date, tomorrowMinutes } = today;
  if (waiting) {
    const { cards, at } = waiting;
    return `${many(cards, "card")} ${cards === 1 ? "comes" : "come"} back in ${waitFor(at)}.`;
  }
  const day = ahead.findIndex((cards, index) => index > 0 && cards > 0);
  if (day === -1) return "No reviews are planned for the next 30 days.";
  if (day === 1) return `Tomorrow has ${many(ahead[1], "review")}, about ${many(tomorrowMinutes, "minute")}.`;
  const name = dayName(date, day);
  return `The next reviews come on ${day < 7 ? name.weekday : name.plain}: ${number(ahead[day])}.`;
}

function Ahead({ today }) {
  const { ahead, date } = today;
  const most = Math.max(...ahead, 1);
  const weeks = [0, 7, 14, 21, 28].map((start) => ahead.slice(start, start + 7));
  const label =
    `Cards over the next 30 days. Today has ${number(ahead[0])} left, tomorrow has ${number(ahead[1])}. ` +
    `The most on one day is ${number(most)}.`;
  return html`
    <section class="ak-box ak-ahead">
      <h2>Next 30 days</h2>
      <div class="ak-days" role="img" aria-label=${label}>
        ${weeks.map((days, week) => html`
          <div key=${week}>
            <div class="ak-week">
              ${days.map((cards, index) => {
                const day = week * 7 + index;
                const side = day < 4 ? "start" : day > 25 ? "end" : "mid";
                return html`
                  <i key=${day} data-now=${day ? undefined : ""} style=${{ "--h": `${cards ? Math.max(3, (cards / most) * 100) : 0}%` }}>
                    <span class="ak-tip" data-side=${side}><b>${many(cards, day ? "review" : "card")}</b>${PLACES[day] ?? dayName(date, day).short}</span>
                  </i>
                `;
              })}
            </div>
            <small>${dayName(date, week * 7).plain}</small>
          </div>
        `)}
      </div>
    </section>
  `;
}

function Decks({ decks }) {
  const most = Math.max(...decks.map(left), 1);
  return html`
    <section class="ak-box ak-decks">
      <h2>Decks</h2>
      <ul>
        ${decks.map((deck) => {
          const cards = left(deck);
          const width = cards ? `${Math.max(9, (cards / most) * 100)}%` : "0%";
          return html`
            <li key=${deck.id}>
              <button type="button" disabled=${!cards} onClick=${() => go(review(deck.id))}
                aria-label=${cards ? `Study ${deck.name}, ${many(cards, "card")}` : `${deck.name}, done for today`}>
                <span><b>${deck.name}</b><small>${many(deck.cards, "card")}</small></span>
                <span class="ak-len" style=${{ "--w": width }}><${Mix} counts=${deck} /></span>
                <strong>${cards ? number(cards) : "Done"}</strong>
                <${Icon} name="chevron-right" />
              </button>
            </li>
          `;
        })}
      </ul>
    </section>
  `;
}

export function NoCards() {
  return html`
    <main class="ak-page ak-alone">
      <${Empty} icon="layers" title="No cards yet">
        <p>Sync from Anki once, and they appear here.</p>
        <ol>
          <li>In Anki on your computer, open Preferences, then Syncing.</li>
          <li>Enter the sync server’s address and your sync account. Both are on the <a class="om-link" href="/">hub’s page</a>.</li>
          <li>Press Sync, and choose to upload.</li>
        </ol>
      </${Empty}>
    </main>
  `;
}

export function Today({ hub, load }) {
  const today = load.data;
  const main = useFocus(today ? "here" : "");
  const canStart = Boolean(today && !today.noCards && left(today.counts));
  const start = useRef(canStart);
  start.current = canStart;

  useEffect(() => {
    const keys = (event) => {
      const plain = !(event.ctrlKey || event.metaKey || event.altKey || event.repeat);
      if (event.key !== " " || !plain || !start.current || takesKeys(event.target)) return;
      event.preventDefault();
      go(review());
    };
    // Someone comes back to the page after a while, perhaps on another day.
    const back = () => document.visibilityState === "visible" && load.reload();
    addEventListener("keydown", keys);
    document.addEventListener("visibilitychange", back);
    return () => {
      removeEventListener("keydown", keys);
      document.removeEventListener("visibilitychange", back);
    };
  }, [load.reload]);

  // Files that arrive in the background.
  const arriving = hub.sync?.gettingMedia;
  useEffect(() => {
    if (arriving === undefined) return undefined;
    const timer = setTimeout(() => hub.api.get("sync").catch(() => {}), 3000);
    return () => clearTimeout(timer);
  }, [hub.sync]);

  if (!today) return html`<${Waiting} load=${load} />`;
  if (today.noCards) return html`<${NoCards} />`;

  const { counts } = today;
  const cards = left(counts);
  const title = cards
    ? `${many(cards, "card")} ${counts.done ? "left today" : "today"}`
    : counts.done ? "Done for today" : "Nothing to review today";
  const kinds = [
    ["blue", counts.review, "to review"],
    ["amber", counts.learning, "learning"],
    ["green", counts.new, "new"],
  ];
  const facts = [
    [today.remembered === null ? "–" : percent(today.remembered), today.remembered === null ? "no reviews this month yet" : "remembered this month"],
    [number(today.streak), today.streak === 1 ? "day in a row" : "days in a row"],
    [number(today.knownWell), today.knownWell === 1 ? "card you know well" : "cards you know well"],
  ];
  return html`
    <main class="ak-page ak-today" ref=${main} tabindex="-1" aria-label="Today">
      <section class="ak-head">
        <div>
          <p>${dayName(today.date).long}</p>
          <h1>${title}</h1>
          <p class="ak-lead">${cards ? `About ${many(today.minutes, "minute")}` : when(today)}</p>
        </div>
        ${cards
          ? html`<button type="button" class="om-btn om-primary ak-big" onClick=${() => go(review())}>
              ${counts.done ? "Continue review" : "Start review"}<kbd class="om-kbd ak-wide">Space</kbd>
            </button>`
          : null}
      </section>
      <section class="ak-plan" aria-label="Cards left today">
        <${Mix} counts=${counts} done=${counts.done} large />
        <ul class="ak-key">
          ${cards
            ? kinds.map(([tone, value, label]) => html`<li key=${tone}><i data-tone=${tone} /><b>${number(value)}</b> ${label}</li>`)
            : html`<li><i data-tone="neutral" data-done="" /><b>${number(counts.done)}</b> finished</li>`}
        </ul>
        ${arriving > 0 && html`
          <p class="ak-arriving" role="status">Getting your images and sounds, ${number(arriving)} so far</p>
        `}
      </section>
      <${Decks} decks=${today.decks} />
      <${Ahead} today=${today} />
      <section class="ak-facts" aria-label="How it goes">
        ${facts.map(([value, label]) => html`<div key=${label}><b>${value}</b><span>${label}</span></div>`)}
      </section>
    </main>
  `;
}
