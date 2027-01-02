// Small parts that several screens use.
import { html, useEffect, useLayoutEffect, useRef, useState } from "./lib.js";

export function Icon({ name, size = 16 }) {
  return html`<span class="ak-icon" dangerouslySetInnerHTML=${{ __html: Omakase.icon(name, size) }} />`;
}

// The four answers, as the server counts them: 1 is Again.
export const ANSWERS = [
  { rating: 1, name: "Again", past: "forgotten", tone: "red" },
  { rating: 2, name: "Hard", past: "hard", tone: "amber" },
  { rating: 3, name: "Good", past: "good", tone: "blue" },
  { rating: 4, name: "Easy", past: "easy", tone: "green" },
];

// The plant that stands for an answer: a seed, a bent sprout, a seedling, a plant.
export const Sprig = ({ rating, tone }) =>
  html`<i class="sprig" data-n=${rating - 1} data-tone=${tone} aria-hidden="true" />`;

// What is left today, as a bar. The words beside it say the same.
export function Mix({ counts, done = 0, large = false }) {
  const parts = [
    ["neutral", done],
    ["blue", counts.review],
    ["amber", counts.learning],
    ["green", counts.new],
  ].filter(([, value]) => value);
  return html`
    <div class=${`ak-mix ${large ? "ak-mix-l" : ""}`} aria-hidden="true">
      ${parts.map(
        ([tone, value]) =>
          html`<i key=${tone} data-tone=${tone} data-done=${tone === "neutral" ? "" : undefined}
            style=${{ flexGrow: value }} />`,
      )}
    </div>
  `;
}

// A card in a list. An image alone has no words.
export const nameOf = (card) => card.front || "A card without text";

export const left = (counts) => counts.review + counts.learning + counts.new;

export function Notice({ tone = "amber", children, action, onAction }) {
  return html`
    <div class="om-notice ak-notice" data-tone=${tone} role="status">
      <span>${children}</span>
      ${action && html`<button type="button" class="om-btn om-sm" onClick=${onAction}>${action}</button>`}
    </div>
  `;
}

export function Empty({ icon, title, children, action }) {
  return html`
    <div class="om-empty ak-empty">
      <span class="om-tile"><${Icon} name=${icon} size=${20} /></span>
      <h1 class="om-heading">${title}</h1>
      ${children}
      ${action}
    </div>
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

// What a screen shows until it has its data, or instead of it.
export function Waiting({ load, children }) {
  if (load.error) {
    return html`
      <main class="ak-page ak-alone">
        <${Empty} icon="cloud" title=${load.error.status ? "That did not work" : "No connection to the hub"}
          action=${html`<button type="button" class="om-btn" onClick=${load.reload}>Try again</button>`}>
          <p>${load.error.status ? load.error.message : "Your answers are kept there. Check that this device is online."}</p>
        </${Empty}>
      </main>
    `;
  }
  if (load.stage === "new") return html`<main class="ak-page" aria-busy="true" />`;
  return html`
    <main class="ak-page ak-wait" aria-busy="true">
      <p role="status">${load.stage === "long" ? "Getting your cards" : html`<span class="om-sr-only">Loading</span>`}</p>
      ${children ?? html`<i class="ak-bone" data-shape="title" /><i class="ak-bone" /><i class="ak-bone" />`}
    </main>
  `;
}

// A message about something that just happened. It stays longer under the pointer or the focus.
export function Toast({ message, onDone }) {
  const [held, setHeld] = useState(false);
  useEffect(() => {
    if (!message || held) return undefined;
    const timer = setTimeout(onDone, 7000);
    return () => clearTimeout(timer);
  }, [message, held]);
  const hold = (value) => () => setHeld(value);
  return html`
    <div class="om-toast om-notice om-cluster" role="status" onPointerEnter=${hold(true)}
      onPointerLeave=${hold(false)} onFocusIn=${hold(true)} onFocusOut=${hold(false)}>
      ${message && html`
        <span class="om-grow">${message.text}</span>
        ${message.action && html`<button type="button" class="om-btn om-sm" onClick=${() => {
          message.onAction();
          onDone();
        }}>${message.action}</button>`}
      `}
    </div>
  `;
}

// Puts the focus on an element when `when` changes, without scrolling to it.
export function useFocus(when) {
  const element = useRef(null);
  useEffect(() => element.current?.focus({ preventScroll: true }), [when]);
  return element;
}

// If the element with the focus has gone away, the keyboard would start again at the top.
export function useKeepFocus(element, when) {
  useLayoutEffect(() => {
    const active = document.activeElement;
    if (active === document.body || !active.getClientRects().length) element.current?.focus({ preventScroll: true });
  }, [when]);
}
