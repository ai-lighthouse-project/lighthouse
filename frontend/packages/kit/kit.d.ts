// The panel library's `agKit` (frontend/packages/kit/src/kit.js), served to every panel at /_lighthouse/kit.js with its
// colours at /_lighthouse/kit.css: part of the apps' contract, versioned with the protocol (DESIGN.md, "Apps"). A plain script: `<script src="/_lighthouse/kit.js"></script>` sets `window.agKit`.

/** An attribute of `el`: left out when null, undefined or false. */
export type AgKitAttr = string | number | boolean | null | undefined | ((ev: Event) => void);

/** What `el` appends: nodes as they are, anything else as its text; arrays flattened; null, undefined, false left out. */
export type AgKitChild = Node | string | number | boolean | null | undefined | AgKitChild[];

export interface AgKit {
  /** An element: each attribute set -- "class", "text" (its text), "html" (the panel's own markup only: never what a
   * user or an agent wrote), "value" and "checked" (the element's own), "on<event>" (a listener), any other set as
   * given (true: present) -- and each child appended. */
  el<K extends keyof HTMLElementTagNameMap>(
    tag: K,
    attrs?: Record<string, AgKitAttr> | null,
    ...kids: AgKitChild[]
  ): HTMLElementTagNameMap[K];
  el(tag: string, attrs?: Record<string, AgKitAttr> | null, ...kids: AgKitChild[]): HTMLElement;
  /** How long ago `t` (epoch seconds) was, as the platform says it: "45s ago", "3m ago", "2h ago", "4d ago"; "never"
   * for none. */
  ago(t: number | null | undefined): string;
  /** `box`'s children made `kids`: each child of `box` the same as one of them (its markup) kept in its place, so a
   * list drawn anew replaces only what changed (a selection, an image loaded, a menu's place kept). */
  patch(box: Element, kids: Iterable<Node> | DocumentFragment): void;
}

/** `window.agKit`, which /_lighthouse/kit.js sets. */
export interface AgKitGlobal {
  agKit: AgKit;
}
