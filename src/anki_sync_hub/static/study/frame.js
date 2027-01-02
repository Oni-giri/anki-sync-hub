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

// The document for one side of a framed card. `media` is the address of the account's files.
export function cardDocument(face, side, { media, dark, ink }) {
  const mode = dark ? " nightMode night_mode" : "";
  return (
    `<!doctype html><html class="${dark ? "dark" : ""}"><head><meta charset="utf-8">` +
    `<base href="${attribute(media)}">` +
    `<style>${BASE_STYLE}:root { --ink: ${ink} }</style><style>${face.css}</style></head>` +
    `<body class="${attribute(face.cardClass)}${mode}"><div id="qa">${face[side].html}</div></body></html>`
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

  for (const link of page.querySelectorAll("[href]:not(base, link)")) link.removeAttribute("href");
  // SVG has its own kind of link.
  for (const link of page.querySelectorAll("a")) {
    link.removeAttributeNS("http://www.w3.org/1999/xlink", "href");
  }

  page.addEventListener("keydown", onKey);
  page.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-audio]");
    if (button) onPlay(button.dataset.audio);
  });
  // Otherwise the number keys would go to the card after a click into it.
  const leave = () => setTimeout(() => document.activeElement === frame && onFocus());
  window.addEventListener("blur", leave);
  page.addEventListener("focusin", leave);

  const fit = () => {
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
      window.removeEventListener("blur", leave);
      window.removeEventListener("resize", fit);
    },
  };
}
