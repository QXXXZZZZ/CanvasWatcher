export type ConversationSummary = {
  id: string;
  title: string;
  updated_at: string | null;
  message_count: number;
};

/** Keeps only well-formed rows from GET /api/ai/chat/conversations. */
export function parseConversationList(value: unknown): ConversationSummary[] {
  const rows = value && typeof value === "object" ? (value as { conversations?: unknown }).conversations : null;
  if (!Array.isArray(rows)) return [];
  return rows.flatMap((row) => {
    if (!row || typeof row !== "object") return [];
    const item = row as Record<string, unknown>;
    if (typeof item.id !== "string" || !item.id) return [];
    return [{
      id: item.id,
      title: typeof item.title === "string" && item.title.trim() ? item.title : "New chat",
      updated_at: typeof item.updated_at === "string" ? item.updated_at : null,
      message_count: typeof item.message_count === "number" ? item.message_count : 0,
    }];
  });
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** Short relative label for recent activity, otherwise a short calendar date. */
export function formatConversationDate(value: string | null, now: Date = new Date()): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const elapsed = now.getTime() - date.getTime();
  if (elapsed < MINUTE) return "Just now";
  if (elapsed < HOUR) return `${Math.floor(elapsed / MINUTE)} min ago`;
  if (elapsed < DAY) return `${Math.floor(elapsed / HOUR)} h ago`;
  if (elapsed < 7 * DAY) return `${Math.floor(elapsed / DAY)} d ago`;
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    ...(date.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }),
  });
}
