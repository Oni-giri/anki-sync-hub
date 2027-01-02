// Shows a card the way its Anki template draws it.
//
// Cards come from shared decks, so they can contain anything. The frame's sandbox runs no script of
// theirs. Never add "allow-scripts": together with "allow-same-origin" it would end the sandbox.
export const SANDBOX = "allow-same-origin";

// What Anki itself puts around a card. Links must not lead anywhere.
const BASE_STYLE = `
:root { color-scheme: light }
:root.dark { color-scheme: dark }
body { margin: 0; padding: 20px; box-sizing: border-box; overflow-wrap: break-word }
body.nightMode { background-color: transparent; color: var(--ink) }
img, video { max-width: 100% }
.replay-button { font: inherit; line-height: 1; min-width: 44px; min-height: 44px; margin: 4px;
  border: 1px solid currentColor; border-radius: 50%; background: none; color: inherit;
  cursor: pointer }
.no-buttons .replay-button { display: none }
`;

const attribute = (value) => value.replaceAll("&", "&amp;").replaceAll('"', "&quot;");

// The frame has the owner's session, so that it gets the account's files. This keeps a card from
// asking the hub for anything else, for example with an image that has an address of the API.
function policy(media) {
  const files = new URL(media, location.href).href;
  return (
    `default-src 'none'; style-src 'unsafe-inline' ${files}; img-src ${files} data:; ` +
    `media-src ${files}; font-src ${files}`
  );
}

// Takes out links, and names that would hide the page's own methods from the app: with
// `<img name="fonts">` in it, `document.fonts` is that image.
function disarm(root) {
  // A form can hide even this one.
  const drop = (part, name) => Element.prototype.removeAttribute.call(part, name);
  for (const link of root.querySelectorAll("a, area")) {
    for (const name of ["href", "ping", "xlink:href"]) drop(link, name);
  }
  for (const part of root.querySelectorAll("embed, form, iframe, img, object")) {
    drop(part, "name");
    if (part.localName === "object") drop(part, "id");
  }
}

// The document for one side of a framed card. `media` is the address of the account's files.
export function cardDocument(face, side, { media, dark, ink }) {
  const mode = dark ? " nightMode night_mode" : "";
  // Nothing in a template loads, runs or can be clicked.
  const card = document.createElement("template");
  card.innerHTML = face[side].html;
  disarm(card.content);
  return (
    `<!doctype html><html class="${dark ? "dark" : ""}"><head><meta charset="utf-8">` +
    `<meta http-equiv="Content-Security-Policy" content="${attribute(policy(media))}">` +
    `<base href="${attribute(media)}">` +
    `<style>${BASE_STYLE}:root { --ink: ${ink} }</style><style>${face.css}</style></head>` +
    `<body class="${attribute(face.cardClass)}${mode}"><div id="qa">${card.innerHTML}</div></body></html>`
  );
}

// Connects a loaded frame to the app. Returns whether the frame tells the app about clicks: Safari
// doesn't do that for a frame without scripts, and then the app has to show its own play buttons.
export function connectFrame(frame, { onKey, onPlay, onFocus }) {
  const page = frame.contentDocument;
  let heard = false;
  page.addEventListener("study-check", () => (heard = true), { once: true });
  page.dispatchEvent(new Event("study-check"));
  page.documentElement.classList.toggle("no-buttons", !heard);

  // The browser has read the card a second time, and can have understood it in another way.
  disarm(page);

  page.addEventListener("keydown", onKey);
  page.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-audio]");
    if (button) onPlay(button.dataset.audio);
  });
  // Otherwise the number keys would go to the card after a click into it.
  let connected = true;
  const leave = () => setTimeout(() => connected && document.activeElement === frame && onFocus());
  window.addEventListener("blur", leave);
  page.addEventListener("focusin", leave);

  const fit = () => {
    if (!connected) return;
    // The style sheet makes it as high as the card. Only what is longer needs more.
    frame.style.blockSize = "";
    const { scrollHeight, clientHeight } = page.documentElement;
    if (scrollHeight > clientHeight) frame.style.blockSize = `${scrollHeight}px`;
  };
  fit();
  for (const image of page.images) {
    if (!image.complete) for (const type of ["load", "error"]) image.addEventListener(type, fit);
  }
  page.fonts?.ready.then(fit);
  window.addEventListener("resize", fit);
  return {
    heard,
    disconnect() {
      connected = false;
      window.removeEventListener("blur", leave);
      window.removeEventListener("resize", fit);
    },
  };
}
