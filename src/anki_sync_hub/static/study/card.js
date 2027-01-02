// A card: its two sides, its images and its sounds.
import { SANDBOX, cardDocument, connectFrame } from "./frame.js";
import { html, useEffect, useLayoutEffect, useRef, useState } from "./lib.js";
import { Icon } from "./parts.js";

// Sounds play one after another, and a new card stops the last one.
const player = new Audio();
let waiting = [];
player.addEventListener("ended", () => playNext());
player.addEventListener("error", () => playNext());

function playNext() {
  const address = waiting.shift();
  if (!address) return;
  player.src = address;
  // Until the user has touched the page, the browser can refuse. The buttons are still there.
  player.play().catch(() => {});
}

export function playSounds(addresses) {
  waiting = addresses.filter(Boolean);
  player.pause();
  playNext();
}

// The front as a few words, to speak about the card later.
export function shortFront(face) {
  if (face.kind === "frame") return null;
  const page = new DOMParser().parseFromString(face.front.html, "text/html");
  const text = page.body.textContent.trim();
  return text && text.length <= 40 ? text : null;
}

const Html = ({ as = "span", value, ...rest }) =>
  html`<${as} ...${rest} dangerouslySetInnerHTML=${{ __html: value }} />`;

function Sounds({ addresses, label }) {
  const real = addresses.filter(Boolean);
  if (!real.length) return null;
  return html`
    <span class="ak-sounds">
      ${real.map(
        (address, index) => html`
          <button key=${address} type="button" class="om-btn om-icon-btn" onClick=${() => playSounds([address])}
            aria-label=${real.length > 1 ? `Play sound ${index + 1} of the ${label}` : `Play the ${label}`}>
            <${Icon} name="play" size=${18} />
          </button>
        `,
      )}
    </span>
  `;
}

// An image that isn't here yet says so, and is asked for again.
function useImages(element, arriving) {
  const coming = useRef(arriving);
  coming.current = arriving;
  // Before the browser draws the card, because an image can fail at once.
  useLayoutEffect(() => {
    const card = element.current;
    const timers = new Set();
    const missing = (event) => {
      const image = event.target;
      if (image.localName !== "img") return;
      let note = image.nextElementSibling;
      if (!note?.matches(".ak-missing")) {
        note = document.createElement("span");
        note.className = "ak-missing";
        image.after(note);
      }
      image.hidden = true;
      note.textContent = coming.current ? "Still downloading" : "This image is missing";
      const timer = setTimeout(() => {
        timers.delete(timer);
        const address = new URL(image.src);
        address.searchParams.set("again", Date.now());
        image.src = address;
      }, 5000);
      timers.add(timer);
    };
    const arrived = (event) => {
      const image = event.target;
      if (image.localName !== "img" || !image.hidden) return;
      image.hidden = false;
      image.nextElementSibling?.matches(".ak-missing") && image.nextElementSibling.remove();
    };
    card.addEventListener("error", missing, true);
    card.addEventListener("load", arrived, true);
    return () => {
      card.removeEventListener("error", missing, true);
      card.removeEventListener("load", arrived, true);
      timers.forEach(clearTimeout);
    };
  }, []);
}

// While the answer is hidden, the front stands in the middle. It moves up when the answer comes.
function useDrop(element, face, open) {
  useLayoutEffect(() => {
    const card = element.current;
    const place = () => {
      const [front, back] = [card.querySelector(".ak-front"), card.querySelector(".ak-back-side")];
      if (!front || !back) return;
      const style = getComputedStyle(card);
      const room = card.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
      const all = front.offsetHeight + parseFloat(style.rowGap) + back.offsetHeight;
      const now = Math.max(0, (room - all) / 2);
      const middle = Math.max(0, (room - front.offsetHeight) / 2);
      card.style.setProperty("--drop", `${Math.max(0, middle - now)}px`);
      card.dataset.fits = String(front.offsetHeight <= room);
    };
    place();
    const watch = new ResizeObserver(place);
    watch.observe(card);
    for (const part of card.children) watch.observe(part);
    return () => watch.disconnect();
  }, [face, open]);
}

function PlainCard({ face, open, arriving, children }) {
  const element = useRef(null);
  useImages(element, arriving);
  useDrop(element, face, open);
  const cloze = face.kind === "cloze";
  const front = cloze && open ? face.back.html : face.front.html;
  const { html: answer, details, audio } = face.back;
  const [first, ...rest] = details;
  const below = cloze ? details.length > 0 || audio.some(Boolean) : true;
  return html`
    <article ref=${element} class="om-card card" data-open=${String(open)} data-long=${face.size} lang=${face.lang}>
      ${children}
      <div class="ak-front">
        <${Html} value=${front} />
        ${face.hint && html`<small>Hint: <${Html} value=${face.hint} /></small>`}
        <${Sounds} addresses=${face.front.audio} label="front" />
      </div>
      ${below && html`
        <section class="ak-back-side" aria-hidden=${String(!open)}>
          <hr />
          ${!cloze && answer && html`<${Html} as="h2" value=${answer} />`}
          ${first && html`<${Html} as="div" class="line" value=${first} />`}
          ${rest.map((line, index) => html`<${Html} key=${index} as="div" class="line eg" value=${line} />`)}
          <${Sounds} addresses=${audio} label="back" />
        </section>
      `}
    </article>
  `;
}

const isDark = () => document.documentElement.dataset.theme.endsWith("-dark");

// Tells when the theme changes, because a frame has its own copy of it.
function useDark() {
  const [dark, setDark] = useState(isDark);
  useEffect(() => {
    const watch = new MutationObserver(() => setDark(isDark()));
    watch.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    return () => watch.disconnect();
  }, []);
  return dark;
}

function FramedCard({ face, open, media, onKey, onFocus, children }) {
  const dark = useDark();
  const connection = useRef(null);
  const [heard, setHeard] = useState(true);
  const side = open ? "back" : "front";
  const handlers = useRef({});
  handlers.current = { onKey, onFocus };
  useEffect(() => () => connection.current?.disconnect(), []);

  const loaded = (event) => {
    connection.current?.disconnect();
    connection.current = connectFrame(event.target, {
      onKey: (key) => handlers.current.onKey(key),
      onFocus: () => handlers.current.onFocus(),
      onPlay: (sound) => {
        const [from, index] = sound.split(":");
        playSounds([face[from === "q" ? "front" : "back"].audio[Number(index)]]);
      },
    });
    setHeard(connection.current.heard);
  };
  const ink = getComputedStyle(document.getElementById("app")).color;
  const page = cardDocument(face, side, { media, dark, ink });
  return html`
    <article class="om-card card ak-framed" data-open=${String(open)}>
      ${children}
      <iframe key=${`${side} ${dark}`} sandbox=${SANDBOX} srcdoc=${page} title="Card" onLoad=${loaded} />
      ${!heard && html`<${Sounds} addresses=${face[side].audio} label=${side} />`}
    </article>
  `;
}

export function Card({ face, ...rest }) {
  return face.kind === "frame"
    ? html`<${FramedCard} face=${face} ...${rest} />`
    : html`<${PlainCard} face=${face} ...${rest} />`;
}
