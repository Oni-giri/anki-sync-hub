// Requests to the hub.

// The server could not be reached, or had no answer. The request may or may not have arrived.
export class NoAnswer extends Error {}

// The server said no, and why.
export class Refused extends Error {
  constructor(status, body) {
    super(body.detail && typeof body.detail === "string" ? body.detail : "That did not work.");
    this.status = status;
    this.body = body;
  }
}

// The sign-in is over. The page is about to leave.
export class SignedOut extends Error {}

function signIn() {
  const next = encodeURIComponent(location.pathname + location.search);
  location.assign(`/?next=${next}`);
  throw new SignedOut();
}

export async function request(path, { method = "GET", body, keepalive = false } = {}) {
  let response, answer;
  try {
    response = await fetch(`/api/study/${path}`, {
      method,
      keepalive,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (response.status === 401) signIn();
    if (!response.headers.get("Content-Type")?.startsWith("application/json")) {
      // Umbrel's own sign-in page, or a gateway that has nothing behind it.
      if (response.ok) location.reload();
      throw new NoAnswer();
    }
    answer = await response.json();
  } catch (error) {
    if (error instanceof SignedOut || error instanceof NoAnswer) throw error;
    throw new NoAnswer();
  }
  if (response.ok) return answer;
  // 502 is the hub without its study service.
  if (response.status === 502 || response.status === 504) throw new NoAnswer();
  throw new Refused(response.status, answer);
}

// The requests of one account. `onState` gets what each response says about the sync.
export function accountApi(id, onState) {
  const call = async (path, options) => {
    try {
      const answer = await request(`accounts/${id}/${path}`, options);
      if ("unsent" in answer) onState(answer);
      return answer;
    } catch (error) {
      if (error instanceof Refused && "unsent" in error.body) onState(error.body);
      throw error;
    }
  };
  return {
    id,
    media: `/api/study/accounts/${id}/media/`,
    get: (path) => call(path),
    post: (path, body, options) => call(path, { method: "POST", body, ...options }),
    put: (path, body) => call(path, { method: "PUT", body }),
    patch: (path, body) => call(path, { method: "PATCH", body }),
    remove: (path) => call(path, { method: "DELETE" }),
  };
}
