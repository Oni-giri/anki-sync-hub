// What every screen uses: Preact with htm, the address bar, storage, and loading data.
import { Fragment, h, render } from "./vendor/preact.js";
import {
  useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState,
} from "./vendor/hooks.js";
import htm from "./vendor/htm.js";

export const html = htm.bind(h);
export {
  Fragment, render, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState,
};

// Words

const NUMBER = new Intl.NumberFormat("en-US");
export const number = (value) => NUMBER.format(value);
export const many = (value, word, plural = `${word}s`) =>
  `${number(value)} ${value === 1 ? word : plural}`;
export const percent = (share) => `${Math.round(share * 100)}%`;

// A day without a time, such as "2027-01-02". Noon is the same day in every time zone.
export function dayName(date, offset = 0) {
  const day = new Date(`${date}T12:00:00Z`);
  day.setUTCDate(day.getUTCDate() + offset);
  const part = (options) => day.toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });
  return {
    long: `${part({ weekday: "long" })}, ${part({ day: "numeric", month: "long" })}`,
    short: `${part({ weekday: "short" })} ${part({ day: "numeric", month: "short" })}`,
    weekday: part({ weekday: "long" }),
    plain: part({ day: "numeric", month: "short" }),
  };
}

// "12 minutes" until a time in seconds.
export function waitFor(seconds) {
  const minutes = Math.max(1, Math.ceil((seconds * 1000 - Date.now()) / 60000));
  return minutes < 100 ? many(minutes, "minute") : many(Math.round(minutes / 60), "hour");
}

// Storage. A browser can forbid it, and the app works without it.

export function stored(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function store(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // The choice lasts until the page is closed.
  }
}

// The address

const MOVED = "study-moved";

export function go(path, { replace = false } = {}) {
  if (replace) history.replaceState(null, "", path);
  else history.pushState(null, "", path);
  dispatchEvent(new Event(MOVED));
}

export function useAddress() {
  const read = () => location.pathname + location.search;
  const [address, setAddress] = useState(read);
  useEffect(() => {
    const update = () => setAddress(read());
    addEventListener("popstate", update);
    addEventListener(MOVED, update);
    return () => {
      removeEventListener("popstate", update);
      removeEventListener(MOVED, update);
    };
  }, []);
  return new URL(address, location.origin);
}

// A link inside the app. Another button or key still opens a new tab.
export function Link({ to, children, ...rest }) {
  const open = (event) => {
    if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey)
      return;
    event.preventDefault();
    go(to);
  };
  return html`<a href=${to} onClick=${open} ...${rest}>${children}</a>`;
}

// Loading

// Loads once for each `key`. After a while `stage` says that it takes time: "slow" after 300 ms,
// and "long" when it is more than reading a local file.
export function useLoad(load, key) {
  const [state, setState] = useState({ key, data: null, error: null, stage: "new" });
  const latest = useRef(0);
  const reload = useCallback(async () => {
    const run = ++latest.current;
    const mine = (change) =>
      run === latest.current &&
      setState((old) => ({ ...(old.key === key ? old : { data: null }), key, ...change }));
    mine({ error: null, stage: "new" });
    const timers = [
      setTimeout(mine, 300, { stage: "slow" }),
      setTimeout(mine, 2500, { stage: "long" }),
    ];
    try {
      const data = await load();
      mine({ data, error: null, stage: "done" });
    } catch (error) {
      mine({ error, stage: "done" });
    } finally {
      timers.forEach(clearTimeout);
    }
  }, [key]);
  useEffect(() => {
    reload();
    return () => latest.current++;
  }, [reload]);
  const setData = useCallback(
    (data) => setState((old) => ({ ...old, data: typeof data === "function" ? data(old.data) : data })),
    [],
  );
  const current = state.key === key ? state : { data: null, error: null, stage: "new" };
  return { ...current, reload, setData };
}

export const pause = (milliseconds) => new Promise((done) => setTimeout(done, milliseconds));

// Something in the page that handles keys by itself.
export const takesKeys = (target) =>
  Boolean(target.closest?.("a, button, input, textarea, select, dialog, [contenteditable]"));
export const takesText = (target) =>
  Boolean(target.closest?.("input, textarea, select, [contenteditable]"));
