// How much is known, and how well it stays.
import { html, number, percent, useLoad } from "./lib.js";
import { NoCards, Waiting, useFocus } from "./parts.js";

const LENGTHS = ["1 day", "1 week", "3 weeks", "2 months", "6 months", "1 year or more"];
// From this group on, a card is known well.
const KNOWN = 2;
// Closer than this, the target counts as reached.
const NEAR = 0.02;

const sum = (values) => values.reduce((all, value) => all + value, 0);

function Lengths({ lengths }) {
  const most = Math.max(...lengths, 1);
  const stage = (index) => (index < KNOWN ? "grow" : "know");
  return html`
    <section class="ak-box ak-reach">
      <h2>How long you remember</h2>
      <p>Cards, by the time until you see them again</p>
      <ul>
        ${lengths.map((cards, index) => html`
          <li key=${index} data-stage=${stage(index)}>
            <span>${LENGTHS[index]}</span><i style=${{ "--w": `${(cards / most) * 100}%` }} aria-hidden="true" /><b>${number(cards)}</b>
          </li>
        `)}
      </ul>
      <div class="ak-legend">
        <span data-stage="grow"><i />Still growing, ${number(sum(lengths.slice(0, KNOWN)))}</span>
        <span data-stage="know"><i />You know them, ${number(sum(lengths.slice(KNOWN)))}</span>
      </div>
    </section>
  `;
}

// One sentence for all decks, if they have the same target.
function advice(remembered, target) {
  if (target === null) return "The share of reviews that you did not forget.";
  const goal = `Your target is ${percent(target)}`;
  if (remembered >= target - NEAR) return `${goal}, so nothing needs to change.`;
  return `${goal}. Shorter answers and fewer new cards a day help.`;
}

function Remembered({ remembered, decks }) {
  if (remembered === null) {
    return html`
      <section class="ak-box ak-recall">
        <h2>Remembered this month</h2>
        <p>There are no reviews this month yet. This shows how many cards you did not forget.</p>
      </section>
    `;
  }
  const targets = new Set(decks.map((deck) => deck.target).filter((target) => target !== null));
  const shared = targets.size === 1 ? [...targets][0] : null;
  return html`
    <section class="ak-box ak-recall">
      <h2>Remembered this month: ${percent(remembered)}</h2>
      <p>${targets.size > 1 ? "Your decks have different targets." : advice(remembered, shared)}</p>
      <ul>
        ${decks.map((deck) => html`
          <li key=${deck.id}>
            <span>${deck.name}</span>
            <i aria-hidden="true" data-target=${deck.target === null ? undefined : ""}
              style=${{ "--w": percent(deck.remembered), "--target": deck.target === null ? undefined : percent(deck.target) }} />
            <b>${percent(deck.remembered)}</b>
          </li>
        `)}
      </ul>
      ${!decks.length && html`<p class="ak-none">A deck shows up here after 20 reviews in a month.</p>`}
      ${targets.size > 0 && html`
        <div class="ak-legend"><span class="ak-target"><i />${shared === null ? "Target of the deck" : `Target, ${percent(shared)}`}</span></div>
      `}
    </section>
  `;
}

export function Progress({ hub }) {
  const load = useLoad(() => hub.api.get("progress"), "progress");
  const found = load.data;
  const main = useFocus(found ? "here" : "");
  if (!found) return html`<${Waiting} load=${load} />`;
  if (found.noCards) return html`<${NoCards} />`;
  const { knownWell, joined, lengths, remembered, decks } = found;
  return html`
    <main class="ak-page ak-prog" ref=${main} tabindex="-1" aria-label="Progress">
      <section class="ak-head"><div>
        <p>Progress</p>
        <h1>${knownWell ? `You know ${number(knownWell)} ${knownWell === 1 ? "card" : "cards"} well` : "Your first cards are growing"}</h1>
        <p class="ak-lead">${knownWell
          ? `You remember ${knownWell === 1 ? "it" : "them"} for three weeks or more.${joined ? ` ${number(joined)} joined this month.` : ""}`
          : "A card counts as known well once you remember it for three weeks."}</p>
      </div></section>
      <${Lengths} lengths=${lengths} />
      <${Remembered} remembered=${remembered} decks=${decks} />
    </main>
  `;
}
