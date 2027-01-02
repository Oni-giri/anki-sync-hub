// The study app: which account, which screen, and what both have around them.
import { Refused, SignedOut, accountApi, request } from "./api.js";
import {
  Link, html, many, render, store, stored, useAddress, useCallback, useEffect, useMemo,
  useLoad, useState,
} from "./lib.js";
import { Empty, Icon, Notice, Toast, Waiting } from "./parts.js";
import { Add } from "./add.js";
import { Decks } from "./decks.js";
import { Done } from "./done.js";
import { Progress } from "./progress.js";
import { Review } from "./review.js";
import { Slipping } from "./slipping.js";
import { Today } from "./today.js";


const NAME = "Study";
const SCREENS = [
  { name: "Today", path: "/study", icon: "chart-no-axes-column" },
  { name: "Decks", path: "/study/decks", icon: "layers" },
  { name: "Add", path: "/study/add", icon: "plus" },
  { name: "Slipping", path: "/study/slipping", icon: "pencil" },
  { name: "Progress", path: "/study/progress", icon: "trending-up" },
];

const city = (zone) => zone.split("/").at(-1).replaceAll("_", " ");
const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

function ThemeButton() {
  const root = document.documentElement;
  const [dark, setDark] = useState(root.dataset.theme.endsWith("-dark"));
  useEffect(() => {
    const watch = new MutationObserver(() => setDark(root.dataset.theme.endsWith("-dark")));
    watch.observe(root, { attributeFilter: ["data-theme"] });
    return () => watch.disconnect();
  }, []);
  const flip = () => {
    const wanted = dark ? "light" : "dark";
    const system = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    // Back to the system's setting means following it again.
    store("study-theme", wanted === system ? null : wanted);
    Omakase.theme(root, "grove", wanted === system ? "auto" : wanted);
  };
  return html`
    <button type="button" class="om-btn om-ghost om-icon-btn" onClick=${flip}
      aria-label=${dark ? "Use the light theme" : "Use the dark theme"}>
      <${Icon} name=${dark ? "sun" : "moon"} size=${18} />
    </button>
  `;
}

function SyncState({ sync }) {
  const [, again] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => again((n) => n + 1), 30000);
    return () => clearInterval(timer);
  }, []);
  if (!sync) return html`<span class="ak-sync" />`;
  if (sync.unsent) return html`<span class="ak-sync">${many(sync.unsent, "answer")} not sent yet</span>`;
  if (!sync.syncedAt) return html`<span class="ak-sync">Not synced yet</span>`;
  const minutes = Math.floor((Date.now() / 1000 - sync.syncedAt) / 60);
  const ago = minutes < 1 ? "just now" : minutes < 60 ? `${minutes} min ago` : `${many(Math.round(minutes / 60), "hour")} ago`;
  return html`<span class="ak-sync"><${Icon} name="check" size=${15} />Synced ${ago}</span>`;
}

function Tabs({ path, icons, slipping }) {
  const at = (screen) =>
    screen.path === "/study" ? path === "/study" || path.startsWith("/study/done") : path.startsWith(screen.path);
  return SCREENS.map(
    (screen) => html`
      <${Link} key=${screen.path} to=${screen.path} aria-current=${at(screen) ? "page" : undefined}>
        ${icons && html`<${Icon} name=${screen.icon} size=${20} />`}<span>${screen.name}</span>
        ${screen.path === "/study/slipping" && slipping > 0 && html`<em aria-label=${`${slipping} to sort out`}>${slipping > 99 ? "99+" : slipping}</em>`}
      </${Link}>
    `,
  );
}

function Notices({ hub, accounts }) {
  const { sync, api } = hub;
  const [kept, setKept] = useState(() => stored("study-zone-kept"));
  const zone = browserZone();
  const moved = accounts.timezone && zone && zone !== accounts.timezone && kept !== zone;
  const changeZone = async () => {
    try {
      accounts.onTimezone((await request("timezone", { method: "PUT", body: { timezone: zone } })).timezone);
    } catch (error) {
      if (!(error instanceof SignedOut)) hub.say({ text: "The time zone was not changed. Try again." });
    }
  };
  const seen = (loss) => () => api.post("seen", { [loss]: sync[loss] }).catch(() => {});
  return html`
    ${sync?.syncFailed && html`
      <${Notice}>The sync service isn’t answering. You can go on, and your answers are sent later.</${Notice}>
    `}
    ${sync?.skippedAnswers && html`
      <${Notice} action="Hide" onAction=${seen("skippedAnswers")}>
        ${many(sync.skippedAnswers, "answer")} could not be kept, because ${sync.skippedAnswers === 1 ? "its card" : "their cards"} changed elsewhere.
      </${Notice}>
    `}
    ${sync?.lostChanges && html`
      <${Notice} action="Hide" onAction=${seen("lostChanges")}>
        ${many(sync.lostChanges, "change")} could not be kept, because another device replaced the cards.
      </${Notice}>
    `}
    ${moved && html`
      <div class="om-notice ak-notice" data-tone="neutral">
        <span>Your day starts at 4:00 in ${city(accounts.timezone)}. Use ${city(zone)} instead?</span>
        <button type="button" class="om-btn om-sm" onClick=${changeZone}>Use ${city(zone)}</button>
        <button type="button" class="om-btn om-ghost om-sm" onClick=${() => {
          store("study-zone-kept", zone);
          setKept(zone);
        }}>Keep ${city(accounts.timezone)}</button>
      </div>
    `}
  `;
}

function Account({ accounts, account, onAccount }) {
  const address = useAddress();
  const path = address.pathname.replace(/\/+$/, "");
  const [sync, setSync] = useState(null);
  const [message, setMessage] = useState(null);
  const say = useCallback((next) => setMessage({ ...next }), []);
  // Most screens bring this number along.
  const [slipping, setSlipping] = useState(0);
  const api = useMemo(() => accountApi(account.id, (answer) => {
    setSync(answer);
    if ("slipping" in answer) setSlipping(answer.slipping);
  }), [account.id]);
  const hub = { api, sync, say, account };
  const reviewing = path === "/study/review";
  const screen = SCREENS.findLast((known) => path === known.path || (known.path !== "/study" && path.startsWith(`${known.path}/`)));
  // Both of these screens start with what is due today.
  const wantsToday = path === "/study" || path.startsWith("/study/decks");
  const today = useLoad(async () => (wantsToday ? api.get("today") : null), `${account.id} ${wantsToday && screen.name} ${accounts.timezone}`);

  useEffect(() => {
    document.title = reviewing ? `Review · ${NAME}` : screen && screen.path !== "/study" ? `${screen.name} · ${NAME}` : NAME;
  }, [path]);

  const deck = Number(address.searchParams.get("deck")) || null;
  const screens = () => {
    if (path === "/study") return html`<${Today} hub=${hub} load=${today} />`;
    const opened = path.match(/^\/study\/decks(?:\/(\d+))?$/);
    if (opened) return html`<${Decks} hub=${hub} load=${today} deck=${opened[1] ? Number(opened[1]) : null} />`;
    if (path === "/study/add") return html`<${Add} hub=${hub} deck=${deck} />`;
    const fixing = path.match(/^\/study\/slipping(?:\/(\d+))?$/);
    if (fixing) return html`<${Slipping} hub=${hub} card=${fixing[1] ? Number(fixing[1]) : null} />`;
    if (path === "/study/progress") return html`<${Progress} hub=${hub} />`;
    if (path === "/study/done") {
      return html`<${Done} hub=${hub} since=${Number(address.searchParams.get("since")) || 0} deck=${deck} />`;
    }
    return html`
      <main class="ak-page ak-alone">
        <${Empty} icon="search" title="This page doesn’t exist"
          action=${html`<${Link} class="om-btn" to="/study">Back to today</${Link}>`} />
      </main>
    `;
  };
  const toast = html`<${Toast} message=${message} onDone=${() => setMessage(null)} />`;
  if (reviewing) {
    return html`<div class="ak-in" data-screen="study"><${Review} key=${`${account.id} ${deck}`} hub=${hub} deck=${deck} />${toast}</div>`;
  }
  return html`
    <div class="ak-in">
      <header class="ak-top">
        <b class="ak-name">${NAME}</b>
        <nav class="ak-nav" aria-label="Main"><${Tabs} path=${path} slipping=${slipping} /></nav>
        <${SyncState} sync=${sync} />
        ${accounts.list.length > 1 && html`
          <select class="om-input ak-who" aria-label="Account" value=${account.id} onChange=${(event) => onAccount(Number(event.target.value))}>
            ${accounts.list.map((other) => html`<option key=${other.id} value=${other.id}>${other.username}</option>`)}
          </select>
        `}
        <${ThemeButton} />
      </header>
      <div class="ak-body">
        <div class="ak-notices"><${Notices} hub=${hub} accounts=${accounts} /></div>
        ${screens()}
      </div>
      ${SCREENS.length > 1 && html`<nav class="ak-tabs" aria-label="Main"><${Tabs} path=${path} slipping=${slipping} icons /></nav>`}
      ${toast}
    </div>
  `;
}

function Choose({ list, onAccount }) {
  return html`
    <main class="ak-page ak-alone">
      <div class="om-empty ak-empty">
        <span class="om-tile"><${Icon} name="users" size=${20} /></span>
        <h1 class="om-heading">Whose cards do you want to study?</h1>
        <p>You can change this at the top of the page.</p>
        <div class="ak-choice">
          ${list.map((account) => html`<button key=${account.id} type="button" class="om-btn" onClick=${() => onAccount(account.id)}>${account.username}</button>`)}
        </div>
      </div>
    </main>
  `;
}

function App() {
  const load = useLoad(async () => {
    const found = await request("accounts");
    if (found.timezone || !found.accounts.length) return found;
    // The first visit decides when the day starts.
    try {
      const { timezone } = await request("timezone", { method: "PUT", body: { timezone: browserZone() } });
      return { ...found, timezone };
    } catch (error) {
      // A browser can have a name that Anki doesn't know. The day then starts as on the server.
      if (error instanceof Refused) return found;
      throw error;
    }
  }, "accounts");
  const [chosen, setChosen] = useState(() => Number(stored("study-account")));

  const choose = (id) => {
    store("study-account", String(id));
    setChosen(id);
  };
  if (!load.data) return html`<div class="ak-in" data-screen="study"><${Waiting} load=${load} /></div>`;
  const { accounts: list, timezone } = load.data;
  if (!list.length) {
    return html`
      <div class="ak-in" data-screen="study">
        <main class="ak-page ak-alone">
          <${Empty} icon="user-plus" title="Create an account for Anki first"
            action=${html`<a class="om-btn om-primary" href="/">Open the hub’s page</a>`}>
            <p>Your cards come from Anki through a sync account.</p>
          </${Empty}>
        </main>
      </div>
    `;
  }
  const account = list.length === 1 ? list[0] : list.find((known) => known.id === chosen);
  if (!account) return html`<div class="ak-in" data-screen="study"><${Choose} list=${list} onAccount=${choose} /></div>`;
  const accounts = {
    list,
    timezone,
    onTimezone: (zone) => load.setData((old) => ({ ...old, timezone: zone })),
  };
  return html`<${Account} key=${account.id} accounts=${accounts} account=${account} onAccount=${choose} />`;
}

render(html`<${App} />`, document.getElementById("app"));
