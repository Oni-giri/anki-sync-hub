const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const views = ["setup", "login", "offline", "dashboard"];
const userDialog = $("#user-dialog");
const tokenDialog = $("#token-dialog");
const revokeDialog = $("#revoke-dialog");
const guide = $("#mcp-guide");

const USERNAME = /^[A-Za-z0-9][A-Za-z0-9_.@+-]{0,127}$/;
const PASSWORD_MIN = 12;
const POLL_MS = 1500;
// The sync service reads account changes every two seconds, so "running" can still be the old state.
const SETTLE_MS = 6000;

let users = [];
let tokens = [];
// The one full token this page knows: { id, name, value }. The server only keeps its hash.
let newToken = null;
let revoking = null;
let pollTimer = 0;
let settleUntil = 0;
let toastTimer = 0;
let loadCount = 0;

/* ---- small parts ---- */

// Omakase sizes icons with a style attribute, which the content security policy blocks. hub.css sizes them.
function icon(name) {
  const holder = document.createElement("span");
  holder.innerHTML = Omakase.icon(name).replace(/ style="[^"]*"/, "");
  return holder.firstElementChild;
}

function fillIcons() {
  for (const element of $$("[data-icon]")) {
    const svg = icon(element.dataset.icon);
    if (element.matches("span:not([class])")) element.replaceWith(svg);
    else element.prepend(svg);
  }
}

function make(tag, className, ...children) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.append(...children);
  return element;
}

// Everything outside an open dialog is hidden from screen readers, so the guide has its own live region.
function announce(text) {
  const region = guide.open ? $("#guide-live") : $("#live");
  region.textContent = "";
  window.setTimeout(() => { region.textContent = text; }, 50);
}

function hideToast() {
  window.clearTimeout(toastTimer);
  $(".om-toast")?.remove();
}

function toast(text, tone = "green") {
  hideToast();
  const mark = make("span", "om-status");
  mark.dataset.tone = tone;
  mark.setAttribute("aria-hidden", "true");
  const element = make("div", "om-toast om-notice om-cluster", mark, make("span", "om-grow", text));
  const wait = tone === "red" ? 12000 : 6000;
  const start = () => { toastTimer = window.setTimeout(hideToast, wait); };
  element.addEventListener("pointerenter", () => window.clearTimeout(toastTimer));
  element.addEventListener("pointerleave", start);
  $("#dashboard-view").append(element);
  start();
  announce(text);
}

function show(name) {
  for (const view of views) $(`#${view}-view`).hidden = view !== name;
}

function bytes(value) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let number = Number(value || 0);
  let index = 0;
  while (number >= 1024 && index < units.length - 1) { number /= 1024; index += 1; }
  return `${number.toFixed(index ? 1 : 0)} ${units[index]}`;
}

function ago(seconds) {
  const past = Math.max(0, Date.now() / 1000 - seconds);
  const steps = [["year", 31536000], ["month", 2592000], ["day", 86400], ["hour", 3600], ["minute", 60]];
  const step = steps.find(([, size]) => past >= size);
  if (!step) return "just now";
  return new Intl.RelativeTimeFormat("en").format(-Math.floor(past / step[1]), step[0]);
}

/* ---- server ---- */

function errorText(detail, status) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((item) => String(item?.msg ?? "").replace(/^Value error, /, ""))
      .filter(Boolean)
      .join(" ") || `The server refused this (${status}).`;
  }
  return `The server couldn’t do this (${status}). Try again in a moment.`;
}

async function api(path, { method = "GET", body } = {}) {
  let response;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (_) {
    throw new Error("Can’t reach the server. Check your connection and that the app is running.");
  }
  let data;
  try { data = await response.json(); } catch (_) { /* Not from this app. */ }
  if (!response.ok) {
    const error = new Error(errorText(data?.detail, response.status));
    error.status = response.status;
    throw error;
  }
  // Umbrel answers with its own sign-in page once its session ends.
  if (data === undefined) throw new Error("The server sent an unexpected answer. Reload the page and sign in again.");
  return data;
}

// A session that ended is not an error in the thing you were doing: go to the sign-in page and say so.
function sessionEnded(error) {
  if (error.status !== 401) return false;
  signOut();
  formError($("#login-form"), "Your session has ended. Sign in again.");
  return true;
}

function report(error) {
  if (!sessionEnded(error)) toast(error.message, "red");
}

function signOut() {
  window.clearTimeout(pollTimer);
  // Answers still on their way belong to the session that just ended.
  loadCount += 1;
  for (const dialog of $$("dialog[open]")) dialog.close();
  hideToast();
  setNewToken(null);
  users = [];
  tokens = [];
  resetForm($("#login-form"));
  show("login");
  $("#login-form [name=username]").focus();
}

/* ---- forms ---- */

function fieldError(input, text = "") {
  const element = input.closest(".om-field").querySelector(".om-error");
  element.textContent = text;
  element.hidden = !text;
  if (text) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
}

function formError(form, text = "") {
  const element = $(".form-error", form);
  element.textContent = text;
  element.hidden = !text;
}

function clearErrors(form) {
  formError(form);
  for (const input of $$("[aria-invalid]", form)) fieldError(input);
}

function resetForm(form) {
  form.reset();
  clearErrors(form);
}

// checks: { fieldName: (value) => message or "" }. Shows every message and goes to the first one.
function valid(form, checks) {
  clearErrors(form);
  let first = null;
  for (const [name, check] of Object.entries(checks)) {
    const input = form.elements[name];
    const text = check(input.value);
    if (!text) continue;
    fieldError(input, text);
    first ??= input;
  }
  first?.focus();
  return !first;
}

const required = (text) => (value) => (value.trim() ? "" : text);
const newPassword = (value) => (value.length >= PASSWORD_MIN ? "" : `Use at least ${PASSWORD_MIN} characters.`);
function syncUsername(value) {
  const name = value.trim();
  if (!name) return "Enter a username.";
  if (!/^[A-Za-z0-9]/.test(name)) return "Start with a letter or a digit.";
  return USERNAME.test(name) ? "" : "Use only letters, digits, and . _ @ + -";
}

function onSubmit(form, checks, send) {
  const submit = $('button[type="submit"]', form);
  let busy = false;
  form.addEventListener("input", (event) => {
    if (event.target.hasAttribute("aria-invalid")) fieldError(event.target);
    formError(form);
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !valid(form, checks)) return;
    busy = true;
    submit.setAttribute("aria-busy", "true");
    try { await send(form.elements); }
    catch (error) {
      if (form.id === "login-form" || !sessionEnded(error)) formError(form, error.message);
    } finally {
      busy = false;
      submit.removeAttribute("aria-busy");
    }
  });
}

/* ---- dashboard ---- */

const STATES = {
  running: ["green", "Running"],
  starting: ["blue", "Starting"],
  reloading: ["blue", "Restarting"],
  "waiting-for-user": ["amber", "Waiting for an account"],
  stopped: ["red", "Stopped", "The sync service has stopped, so Anki can’t sync. Restart the app to start it again."],
  unknown: ["neutral", "Unknown"],
};

function syncState(raw) {
  if (raw.startsWith("error:")) {
    return ["red", "Not running", `The sync service stopped with error ${raw.slice(6)} and is trying again. If this stays, check the app’s logs.`];
  }
  return STATES[raw] ?? ["neutral", raw];
}

function renderStatus(status) {
  const [tone, label, help] = syncState(status.syncService);
  const badge = $("#sync-state");
  if (badge.textContent !== label) badge.textContent = label;
  badge.dataset.tone = tone;
  const note = $("#sync-help");
  note.hidden = !help;
  note.dataset.tone = tone;
  note.textContent = help ?? "";

  const off = status.syncUsers.filter((user) => !user.enabled).length;
  const on = status.syncUsers.length - off;
  $("#user-count").textContent = status.syncUsers.length;
  $("#user-count-note").textContent = off ? `${on} can sync, ${off} turned off` : on ? "All can sync" : "None yet";
  $("#sync-storage").textContent = bytes(status.storage.syncBytes);
  $("#request-count").textContent = status.metrics
    .reduce((total, metric) => total + Number(metric.requests || 0), 0)
    .toLocaleString("en");
  $("#version").textContent = `Version ${status.version}`;
}

// Redraws a list and keeps the keyboard focus on the control that had it.
function redraw(list, rows) {
  const key = list.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  list.replaceChildren(...rows);
  if (key) $(`[data-key="${key}"]`, list)?.focus();
}

function userRow(user) {
  const toggle = make("input", "om-switch");
  toggle.type = "checkbox";
  toggle.setAttribute("role", "switch");
  toggle.checked = user.enabled;
  toggle.dataset.key = `user-${user.id}`;
  toggle.setAttribute("aria-label", `Sync for ${user.username}`);
  toggle.addEventListener("change", async () => {
    const enabled = toggle.checked;
    // aria-disabled keeps the focus here, which disabled would drop.
    toggle.setAttribute("aria-disabled", "true");
    try {
      await api(`/api/sync-users/${user.id}/enabled`, { method: "PUT", body: { enabled } });
      toast(enabled ? `${user.username} can sync again.` : `${user.username} can’t sync, and its tokens are paused.`);
      await refreshAfterChange();
    } catch (error) {
      toggle.checked = !enabled;
      report(error);
    } finally { toggle.removeAttribute("aria-disabled"); }
  });
  toggle.addEventListener("click", (event) => {
    if (toggle.getAttribute("aria-disabled") === "true") event.preventDefault();
  });
  return make("li", "hub-row", make("span", user.enabled ? "" : "om-muted", user.username), make("label", "om-check", "Sync", toggle));
}

function scopeText(scopes) {
  const list = scopes.split(" ");
  const words = [["read", "read"], ["write", "write"], ["destructive", "delete"]]
    .filter(([scope]) => list.includes(scope))
    .map(([, word]) => word);
  const text = words.join(", ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function tokenRow(token) {
  const paused = users.some((user) => user.id === token.sync_user_id && !user.enabled);
  const use = token.revoked_at
    ? `Revoked ${ago(token.revoked_at)}`
    : paused ? "Paused while sync is off"
    : token.last_used_at ? `Last used ${ago(token.last_used_at)}` : "Never used";
  const row = make(
    "li", "hub-row",
    make(
      "div", "",
      make("span", token.revoked_at ? "om-muted" : "", token.name),
      make("span", "om-meta", `${token.username} · ${scopeText(token.scopes)}`),
      make("span", "om-meta", make("code", "", `${token.token_prefix}…`), ` · ${use}`),
    ),
  );
  if (token.revoked_at) return row;
  const revoke = make("button", "om-btn", "Revoke");
  revoke.type = "button";
  revoke.dataset.key = `token-${token.id}`;
  revoke.setAttribute("aria-label", `Revoke ${token.name}`);
  revoke.addEventListener("click", () => {
    revoking = token;
    clearErrors($("#revoke-form"));
    $("#revoke-name").textContent = token.name;
    revokeDialog.showModal();
  });
  row.append(revoke);
  return row;
}

function renderLists() {
  const active = tokens.filter((token) => !token.revoked_at);
  const revoked = tokens.filter((token) => token.revoked_at);
  const canCreate = users.some((user) => user.enabled);

  $("#users-empty").hidden = users.length > 0;
  $("#add-user").hidden = users.length === 0;
  redraw($("#users"), users.map(userRow));

  $("#tokens-empty").hidden = active.length > 0;
  $("#tokens-empty-text").textContent = canCreate
    ? "Create one to let an AI client or a script work with your decks."
    : users.length ? "Turn on sync for an account first. Each token belongs to one." : "Add a sync account first. Each token belongs to one.";
  $("#add-token").hidden = !canCreate;
  redraw($("#tokens"), active.map(tokenRow));

  $("#revoked").hidden = !revoked.length;
  $("#revoked-summary").textContent = `${revoked.length} revoked ${revoked.length === 1 ? "token" : "tokens"}`;
  redraw($("#revoked-tokens"), revoked.map(tokenRow));
}

async function loadDashboard() {
  const load = ++loadCount;
  const [status, nextTokens] = await Promise.all([api("/api/status"), api("/api/mcp-tokens")]);
  if (load !== loadCount) return;
  // Leave lists that did not change alone, so a background refresh never moves what someone is reading.
  const before = JSON.stringify([users, tokens]);
  users = status.syncUsers;
  tokens = nextTokens;
  renderStatus(status);
  if (before !== JSON.stringify([users, tokens]) || $("#dashboard-view").hidden) renderLists();
  show("dashboard");
  // Once this page is open, signing in again should come back to it.
  if (window.location.search) window.history.replaceState(null, "", "/");

  window.clearTimeout(pollTimer);
  const waiting = status.syncService === "waiting-for-user" && !users.some((user) => user.enabled);
  const settled = status.syncService === "running" || waiting;
  if (!settled || Date.now() < settleUntil) pollTimer = window.setTimeout(refreshQuietly, POLL_MS);
}

async function refreshQuietly() {
  if (document.hidden || $("#dashboard-view").hidden) return;
  try { await loadDashboard(); }
  catch (error) { if (!sessionEnded(error)) pollTimer = window.setTimeout(refreshQuietly, POLL_MS * 4); }
}

async function refreshAfterChange() {
  settleUntil = Date.now() + SETTLE_MS;
  try { await loadDashboard(); } catch (error) { report(error); }
}

async function boot() {
  try {
    const setup = await api("/api/setup/status");
    if (!setup.configured) show("setup");
    else await loadDashboard();
  } catch (error) {
    if (error.status === 401) { show("login"); return; }
    $("#offline-message").textContent = error.message;
    show("offline");
  }
}

/* ---- tokens and the connection guide ---- */

function setNewToken(token) {
  newToken = token;
  $("#token-result").hidden = !token;
  $("#token-result-name").textContent = token ? token.name : "";
  $("#token-value").textContent = token ? token.value : "";
  renderGuide();
}

function renderGuide() {
  const origin = window.location.origin;
  const authorization = `Bearer ${newToken ? newToken.value : "YOUR_TOKEN"}`;
  $("#guide-intro").textContent = newToken
    ? `Everything below already contains the token for ${newToken.name}. Copy what you need now: the token can’t be shown again after you leave this page.`
    : "Replace YOUR_TOKEN with an access token. A token is shown in full only once, right after you create it.";
  $("#guide-token").hidden = !newToken;
  $("#guide-token-value").textContent = newToken ? newToken.value : "";
  $("#mcp-endpoint").textContent = `${origin}/mcp`;
  $("#api-endpoint").textContent = `${origin}/api/v1`;
  $("#mcp-auth-header").textContent = authorization;
  $("#api-example").textContent = `curl ${origin}/api/v1/decks \\\n  -H 'Authorization: ${authorization}'`;
  $("#mcp-config").textContent = JSON.stringify({
    mcpServers: {
      "anki-sync-hub": {
        type: "streamable-http",
        url: `${origin}/mcp`,
        headers: { Authorization: authorization },
      },
    },
  }, null, 2);
}

function openGuide() {
  renderGuide();
  guide.showModal();
  guide.scrollTop = 0;
}

/* ---- copying ---- */

// Browsers only offer the clipboard API on HTTPS and localhost. On plain HTTP, copy from a text area instead. It has to
// sit inside the open dialog: everything outside one is inert, so it can't be selected there and nothing is copied.
function copyByHand(value) {
  const focused = document.activeElement;
  const area = make("textarea", "hub-clipboard");
  area.value = value;
  area.readOnly = true;
  ($("dialog[open]") ?? document.body).append(area);
  area.focus({ preventScroll: true });
  area.setSelectionRange(0, value.length);
  const copied = document.activeElement === area && document.execCommand("copy");
  area.remove();
  focused?.focus({ preventScroll: true });
  return copied;
}

async function copyText(value) {
  if (navigator.clipboard?.writeText) {
    try { await navigator.clipboard.writeText(value); return true; }
    catch (_) { /* Not allowed here: fall through. */ }
  }
  return copyByHand(value);
}

async function copyFrom(button) {
  const source = document.getElementById(button.dataset.copy);
  window.clearTimeout(button.copyTimer);
  if (await copyText(source.textContent)) {
    button.textContent = "Copied";
    announce("Copied.");
  } else {
    window.getSelection().selectAllChildren(source);
    button.textContent = "Press Ctrl+C";
    announce("Couldn’t copy. The text is selected, so you can copy it with the keyboard.");
  }
  button.copyTimer = window.setTimeout(() => { button.textContent = "Copy"; }, 2000);
}

/* ---- events ---- */

// Where the study app wants people back after signing in, or null. Anything else in the address is ignored.
function studyAddress() {
  const next = new URLSearchParams(window.location.search).get("next");
  if (!next || !URL.canParse(next, window.location.origin)) return null;
  const address = new URL(next, window.location.origin);
  const inStudy = address.origin === window.location.origin && /^\/study(\/|$)/.test(address.pathname);
  return inStudy ? address.href : null;
}

onSubmit($("#setup-form"), { username: required("Enter a username."), password: newPassword }, async (fields) => {
  await api("/api/setup", { method: "POST", body: { username: fields.username.value, password: fields.password.value } });
  await boot();
});

onSubmit($("#login-form"), {
  username: required("Enter your username."),
  password: (value) => (value ? "" : "Enter your password."),
}, async (fields) => {
  try {
    await api("/api/login", { method: "POST", body: { username: fields.username.value, password: fields.password.value } });
  } catch (error) {
    if (error.status === 401) {
      fields.password.select();
      error.message = "Wrong username or password.";
    }
    throw error;
  }
  // The study app sends people here to sign in, and gets them back where they were.
  const next = studyAddress();
  if (next) {
    window.location.replace(next);
    return;
  }
  await loadDashboard();
  resetForm($("#login-form"));
});

onSubmit($("#sync-user-form"), { username: syncUsername, password: newPassword }, async (fields) => {
  let user;
  try {
    user = await api("/api/sync-users", { method: "POST", body: { username: fields.username.value, password: fields.password.value } });
  } catch (error) {
    if (error.status !== 409) throw error;
    fieldError(fields.username, "This account already exists. Choose another username.");
    fields.username.focus();
    return;
  }
  userDialog.close();
  toast(`${user.username} added.`);
  await refreshAfterChange();
});

onSubmit($("#mcp-token-form"), { name: required("Enter a name, so you can recognize it later.") }, async (fields) => {
  const name = fields.name.value.trim();
  const scopes = ["read"];
  if (fields.write.checked) scopes.push("write");
  if (fields.destructive.checked) scopes.push("destructive");
  const result = await api("/api/mcp-tokens", {
    method: "POST", body: { sync_user_id: Number(fields.sync_user_id.value), name, scopes },
  });
  setNewToken({ id: result.id, name, value: result.token });
  tokenDialog.close();
  openGuide();
  await refreshAfterChange();
});

onSubmit($("#revoke-form"), {}, async () => {
  const token = revoking;
  try { await api(`/api/mcp-tokens/${token.id}`, { method: "DELETE" }); }
  catch (error) { if (error.status !== 404) throw error; /* Already revoked, which is what was asked. */ }
  // The guide must not offer a token that no longer works.
  if (newToken?.id === token.id) setNewToken(null);
  revokeDialog.close();
  toast(`${token.name} revoked.`);
  await refreshAfterChange();
});

document.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.copy) copyFrom(button);
  else if ("close" in button.dataset) button.closest("dialog").close();
  else if ("openGuide" in button.dataset) openGuide();
  else if ("openUser" in button.dataset) {
    resetForm($("#sync-user-form"));
    userDialog.showModal();
  } else if ("openToken" in button.dataset) {
    resetForm($("#mcp-token-form"));
    $("#token-user").replaceChildren(
      ...users.filter((user) => user.enabled).map((user) => new Option(user.username, user.id)),
    );
    tokenDialog.showModal();
  }
});

// Click outside to close, for the guide only: the other dialogs hold something you typed. A press that starts inside,
// such as selecting text, never closes it.
let pressedOutside = false;
const outside = (event) => {
  const box = guide.getBoundingClientRect();
  return event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom;
};
guide.addEventListener("pointerdown", (event) => { pressedOutside = outside(event); });
guide.addEventListener("click", (event) => { if (pressedOutside && outside(event)) guide.close(); });

const tabs = $$('[role="tab"]');
function selectTab(tab) {
  for (const other of tabs) {
    const selected = other === tab;
    other.setAttribute("aria-selected", String(selected));
    other.tabIndex = selected ? 0 : -1;
    document.getElementById(other.getAttribute("aria-controls")).hidden = !selected;
  }
}
for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = tabs[(tabs.indexOf(tab) + step + tabs.length) % tabs.length];
    selectTab(next);
    next.focus();
  });
}

$("#hide-token").addEventListener("click", () => {
  setNewToken(null);
  $("#add-token").focus();
});
$("#retry-button").addEventListener("click", boot);
$("#logout-button").addEventListener("click", async () => {
  try { await api("/api/logout", { method: "POST", body: {} }); }
  catch (error) { if (error.status !== 401) { report(error); return; } }
  signOut();
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshQuietly(); });

fillIcons();
$("#server-url").textContent = `${window.location.origin}/`;
renderGuide();
boot();
