// press.js's declarations, for what imports it from TypeScript (testing.ts: the fake's ui.followPress) -- the kit's own
// code is plain JavaScript.

/** What a followed press is told: each move with the button held, and its end once -- its release, or none. */
export interface PressFollowed {
  move?: (ev: PointerEvent) => void;
  end: (up: PointerEvent | null) => void;
}
/** Every press followed ended, none released here: the page's word that the button went up elsewhere. */
export function endPresses(): void;
/** The element a followed press of pointer `id` holds the pointer on, if one does. */
export function holding(id: number): Element | null;
/** Press `ev` followed from `el` (lighthouse.ui.followPress) -> a way to end it now. */
export function followPress(el: Element, ev: PointerEvent, on: PressFollowed): () => void;
/** Pointer `id`'s press followed from `el` (null: whichever pointer's). */
export function followPointer(el: Element, id: number | null, on: PressFollowed): () => void;
