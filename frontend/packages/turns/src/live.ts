/** Resolve the latest streamed text against the same saved cursor used on replay.
 * A global high-water row can be ahead of this agent's consumed pages. */
export interface Preview {
  part: string;
  text: string;
  saved?: number;
  message_type?: string;
}

export function visiblePreview(
  preview: Preview | undefined,
  consumed: unknown,
  replies: readonly { preview?: string | null }[] = [],
): Preview | undefined {
  if (!preview?.text.trim() || replies.some((r) => r.preview === preview.part)) return;
  if (preview.saved && typeof consumed === "number" && consumed >= preview.saved) return;
  return preview;
}
