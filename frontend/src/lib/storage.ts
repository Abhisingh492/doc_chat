import { STORED_MESSAGES } from "./limits";
import type { ChatMessage, DocumentSession } from "./types";

// Session data lives in sessionStorage only: closing the tab ends the chat,
// and the server-side data expires on its own after DATA_TTL_HOURS.
const KEY = "docchat:v1";

interface Persisted {
  doc: DocumentSession;
  messages: ChatMessage[];
}

export function loadSession(): Persisted | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Persisted;
    if (!parsed?.doc?.token) return null;
    if (new Date(parsed.doc.expiresAt).getTime() < Date.now()) {
      window.sessionStorage.removeItem(KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function saveSession(doc: DocumentSession | null, messages: ChatMessage[]): void {
  if (typeof window === "undefined") return;
  try {
    if (!doc) window.sessionStorage.removeItem(KEY);
    else window.sessionStorage.setItem(KEY, JSON.stringify({ doc, messages: messages.slice(-STORED_MESSAGES) }));
  } catch {
    /* storage full or disabled: the chat still works, it just won't survive a reload */
  }
}

export function newId(prefix = "m"): string {
  const rand =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID().replace(/-/g, "")
      : Math.random().toString(36).slice(2) + Date.now().toString(36);
  return `${prefix}-${rand.slice(0, 24)}`;
}
