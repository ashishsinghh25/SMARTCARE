// VITE_API_BASE_URL is the server's address when it is hosted elsewhere, with or without "/api" at the end.
// On your own computer it stays empty: the development server passes "/api" on.
export const API_BASE = apiBase(import.meta.env.VITE_API_BASE_URL);

function apiBase(setting) {
  const base = (setting || "").trim().replace(/\/+$/, "");
  return /^https?:\/\/[^/]+$/.test(base) ? `${base}/api` : base || "/api";
}

/** The live connection goes to the same server as the API, unless VITE_SOCKET_URL says otherwise. */
export function getSocketUrl() {
  return import.meta.env.VITE_SOCKET_URL || new URL(API_BASE, window.location.origin).origin;
}

export function getToken() {
  return localStorage.getItem("smartcare_token");
}

export function setToken(token) {
  localStorage.setItem("smartcare_token", token);
}

export function clearToken() {
  localStorage.removeItem("smartcare_token");
}

// 401 codes that mean the stored session is no longer valid (not a wrong password at sign-in).
// AuthContext listens for this event, clears the session and shows the reason on the login page.
export const SESSION_ENDED_EVENT = "smartcare:session-ended";
const SESSION_END_CODES = new Set(["TOKEN_EXPIRED", "TOKEN_REVOKED", "ACCOUNT_INACTIVE", "INVALID_TOKEN"]);

function announceSessionEnded(code, message) {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(SESSION_ENDED_EVENT, { detail: { code, message } }));
  }
}

// A free server goes to sleep when nobody uses it and then needs about a minute to wake up. Before the
// first request after a quiet time, wait until it answers. <ServerWaking /> tells the visitor about it.
export const SERVER_WAKING_EVENT = "smartcare:server-waking";
const QUIET_MS = 10 * 60 * 1000;
const WAKE_LIMIT_MS = 2 * 60 * 1000;
let lastAnswerAt = 0;
let wakingUp = null;

function announceWaking(waking) {
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent(SERVER_WAKING_EVENT, { detail: waking }));
}

async function waitForServer() {
  const giveUpAt = Date.now() + WAKE_LIMIT_MS;
  const notice = setTimeout(() => announceWaking(true), 3000);
  try {
    while (Date.now() < giveUpAt) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 20000);
      try {
        const res = await fetch(`${API_BASE}/health/live`, { signal: controller.signal });
        // On your own computer the development proxy says at once that no server is running.
        const answer = await res.json().catch(() => null);
        if (res.ok || answer) return;
      } catch {
        if (typeof navigator !== "undefined" && navigator.onLine === false) return;
      } finally {
        clearTimeout(timer);
      }
      await new Promise((done) => setTimeout(done, 3000));
    }
  } finally {
    clearTimeout(notice);
    announceWaking(false);
  }
}

/** Download a protected file (e.g. a shared medical record) and hand it to the browser as a file. */
export async function apiDownload(path, fallbackName = "download") {
  const res = await fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${getToken() || ""}` } });
  if (!res.ok) {
    let message = `Download failed (${res.status})`;
    try {
      message = (await res.json()).error || message;
    } catch {
      // not JSON
    }
    throw new ApiError(message, { status: res.status, code: "DOWNLOAD_FAILED" });
  }
  const disposition = res.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="([^"]+)"/);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = match ? match[1] : fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export class ApiError extends Error {
  constructor(message, { status = 0, code = "ERROR", data = {} } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.data = data; // the server's whole answer, for errors that carry more than a message
  }
}

/** Reads an answer sent as lines of JSON, hands each line to onLine as it arrives, and returns the last one. */
async function readLines(res, onLine) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let last = null;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const lines = buffer.split("\n");
      buffer = done ? "" : lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        last = JSON.parse(line);
        onLine(last);
      }
      if (done) return last;
    }
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new ApiError("Request timed out while contacting SMARTCARE server.", { status: 0, code: "TIMEOUT" });
    }
    throw new ApiError("The answer was cut off. Please ask again.", { status: 0, code: "ANSWER_CUT_OFF" });
  }
}

export async function apiFetch(path, options = {}) {
  // onLine: for answers sent as lines of JSON while they are written (application/x-ndjson). It is called
  // with each line as it arrives, and apiFetch returns the last line.
  const { auth = true, headers = {}, timeoutMs = 15000, onLine, ...rest } = options;
  const h = { ...headers };
  if (!(rest.body instanceof FormData) && !h["Content-Type"]) {
    h["Content-Type"] = "application/json";
  }
  if (auth) {
    const t = getToken();
    if (t) h["Authorization"] = `Bearer ${t}`;
  }

  if (Date.now() - lastAnswerAt > QUIET_MS) {
    wakingUp = wakingUp || waitForServer().finally(() => { wakingUp = null; });
    await wakingUp;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...rest,
      headers: h,
      signal: controller.signal,
    });
  } catch (networkErr) {
    clearTimeout(timer);
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      throw new ApiError("Check your internet connection and try again.", { status: 0, code: "OFFLINE" });
    }
    if (networkErr?.name === "AbortError") {
      throw new ApiError("Request timed out while contacting SMARTCARE server.", {
        status: 0,
        code: "TIMEOUT",
      });
    }
    throw new ApiError("Unable to connect to SMARTCARE server.", { status: 0, code: "BACKEND_UNREACHABLE" });
  }
  lastAnswerAt = Date.now();
  const contentType = res.headers?.get("content-type") || "";
  if (onLine && res.ok && contentType.includes("ndjson")) {
    try {
      return await readLines(res, onLine);
    } finally {
      clearTimeout(timer);
    }
  }
  clearTimeout(timer);

  const rawText = await res.text().catch(() => "");
  let data = {};
  let parsedJson = false;
  if (rawText) {
    try {
      data = JSON.parse(rawText);
      parsedJson = true;
    } catch {
      data = {};
    }
  }

  if (!res.ok) {
    const errCode = data.error_code || "";

    // Proxy ECONNREFUSED, gateway failure, or static host returning HTML fallback for missing API
    if (
      ((res.status === 502 || res.status === 504) && !errCode) || // a gateway page; our own 502s name their reason
      errCode === "BACKEND_UNREACHABLE" ||
      (res.status >= 500 && !parsedJson) ||
      (res.status === 404 && !parsedJson && contentType.includes("text/html"))
    ) {
      throw new ApiError("Unable to connect to SMARTCARE server.", {
        status: res.status,
        code: "BACKEND_UNREACHABLE",
      });
    }

    if (errCode === "DATABASE_UNAVAILABLE" || (res.status === 503 && !errCode)) {
      throw new ApiError(data.error || "Database service is temporarily unavailable.", {
        status: res.status,
        code: "DATABASE_UNAVAILABLE",
      });
    }

    // Other 503s name a missing integration (e.g. OTP_DELIVERY_NOT_CONFIGURED); 429 carries the
    // server's "please wait N seconds" message (RATE_LIMITED). Keep the server's message and code.
    if (res.status === 503 || res.status === 429) {
      throw new ApiError(data.error || "This service is temporarily unavailable.", {
        status: res.status,
        code: errCode || (res.status === 429 ? "RATE_LIMITED" : "SERVICE_UNAVAILABLE"),
      });
    }

    if (res.status >= 500) {
      throw new ApiError(data.error || "Something went wrong on the server. Please try again.", {
        status: res.status,
        code: errCode || "SERVER_ERROR",
      });
    }

    if (res.status === 401) {
      if (auth && getToken() && SESSION_END_CODES.has(errCode)) {
        const message =
          errCode === "TOKEN_EXPIRED" ? "Your session has expired. Please sign in again." : data.error || "Please sign in again.";
        announceSessionEnded(errCode, message);
        throw new ApiError(message, { status: 401, code: errCode });
      }
      throw new ApiError(data.error || (auth ? "Please sign in again." : "Incorrect email or password."), {
        status: 401,
        code: errCode || "UNAUTHORIZED",
      });
    }

    throw new ApiError(data.error || `Request failed (${res.status})`, {
      status: res.status,
      code: errCode || "HTTP_ERROR",
      data,
    });
  }

  return data;
}
