// The end of a review: a plant for every card, in the order in which they came.
import { dayName, go, html, many, useLoad, waitFor } from "./lib.js";
import { ANSWERS, Sprig, Waiting, nameOf, useFocus } from "./parts.js";
import { SlippingNote } from "./slipping.js";

const SHOWN = 4;

function lead(done) {
  const { cards, minutes, left, next, waiting, streak, deck } = done;
  const seen = `${many(cards.length, "card")}, in ${many(minutes, "minute")}.`;
  if (left) {
    const where = deck ? "in your other decks" : "for later";
    return `${seen} ${many(left, "card")} left ${next ? where : ""}.`.replace(" .", ".");
  }
  if (waiting) {
    return `${seen} ${many(waiting.cards, "card")} ${waiting.cards === 1 ? "comes" : "come"} back in ${waitFor(waiting.at)}.`;
  }
  return streak > 1 ? `${seen} That makes ${streak} days in a row.` : seen;
}

export function Done({ hub, since, deck }) {
  const query = `session?since=${since}${deck ? `&deck=${deck}` : ""}`;
  const load = useLoad(() => hub.api.get(query), query);
  const main = useFocus(load.data ? "here" : "");
  const done = load.data;
  if (!done) return html`<${Waiting} load=${load} />`;

  const { cards, next, tomorrow, left } = done;
  const remembered = cards.filter((card) => card.rating > 1).length;
  const forgotten = cards.filter((card) => card.rating === 1);
  const tally = ANSWERS.map((answer) => ({ ...answer, count: cards.filter((card) => card.rating === answer.rating).length }));
  const size = cards.length > 120 ? "lots" : cards.length > 40 ? "many" : "few";
  return html`
    <main class="ak-page ak-done" ref=${main} tabindex="-1" aria-label="End of the review">
      <section class="ak-head">
        <div>
          <p>${dayName(done.date).long}</p>
          <h1>${left && done.deck ? `${done.deck.split("::").at(-1)} is done` : left ? "Done for now" : "Done for today"}</h1>
          <p class="ak-lead">${cards.length ? lead(done) : "Nothing was answered in this review."}</p>
        </div>
      </section>
      ${cards.length > 0 && html`
        <section class="ak-box ak-row">
          <h2>You remembered ${remembered} of ${cards.length} first time</h2>
          <p>Each plant is a card, in the order you saw them.</p>
          <div class="ak-plants" role="img" aria-label=${tally.map(({ count, past }) => `${count} ${past}`).join(", ")} data-size=${size}>
            ${cards.map((card) => {
              const { rating, tone, name } = ANSWERS[card.rating - 1];
              return html`
                <i key=${card.id} data-tone=${tone}>
                  <${Sprig} rating=${rating} />
                  <span class="ak-tip" data-side="mid"><b lang=${card.lang}>${nameOf(card)}</b>${name}</span>
                </i>
              `;
            })}
          </div>
          <ul class="ak-key">
            ${tally.map(({ rating, tone, count, past }) => html`
              <li key=${rating} data-tone=${tone}><${Sprig} rating=${rating} /><b>${count}</b> ${past}</li>
            `)}
          </ul>
        </section>
      `}
      <div class="ak-after">
        ${forgotten.length > 0 && html`
          <section class="ak-box ak-missed">
            <h2>Forgotten today</h2>
            <ul>
              ${forgotten.slice(0, SHOWN).map((card) => html`
                <li key=${card.id}><b lang=${card.lang}>${nameOf(card)}</b><span>${card.back}</span></li>
              `)}
            </ul>
            ${forgotten.length > SHOWN && html`<p>And ${forgotten.length - SHOWN} more.</p>`}
          </section>
        `}
        <section class="ak-box ak-next">
          <h2>${next ? `Next: ${next.name}` : `Tomorrow: ${many(tomorrow.reviews, "review")}`}</h2>
          <p>${next
            ? `${many(next.cards, "card")}, about ${many(next.minutes, "minute")}.`
            : tomorrow.reviews ? `About ${many(tomorrow.minutes, "minute")}.` : "You have a day off."}</p>
          ${next && html`<button type="button" class="om-btn om-primary ak-big" onClick=${() => go(`/study/review?deck=${next.id}`)}>Study ${next.name}</button>`}
          <button type="button" class="om-btn ak-big" onClick=${() => go("/study")}>Back to today</button>
        </section>
      </div>
      <${SlippingNote} count=${done.slipping} />
    </main>
  `;
}
