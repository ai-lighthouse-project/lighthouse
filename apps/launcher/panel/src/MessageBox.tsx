import { useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import { StrokeIcon } from "@galaxia/ui/Icon";
import { attachImages, send, typed } from "./actions";
import { Tip } from "./Chip";
import { ICONS } from "./icons";
import { useLauncher } from "./store";

/** The page's message box, if it is drawn. */
let box: HTMLTextAreaElement | null = null;
/** The message box in focus (not while something is started from the page) -- while this frame has the keyboard (the
 * page gave it: the tab came in sight, the new-tab key) alone: told late, as the panel starts after the tab came, it
 * takes none from where the reader has put it since (a box opened in the list: the page's slots.ts, keysFree). */
export function focusBox(): void {
  if (box && !box.disabled && document.hasFocus()) box.focus({ preventScroll: true });
}

/** The message box as tall as what is in it, two lines to eight (its CSS's min and max). */
function fit(t: HTMLTextAreaElement): void {
  t.style.height = "auto";
  t.style.height = `${t.scrollHeight + 2}px`;
}

export function MessageBox({ children }: { children: ReactNode }) {
  const s = useLauncher();
  const ref = useRef<HTMLTextAreaElement | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const attaching = s.busy === "Attaching…";
  const attach = (files: File[]) => {
    void attachImages(files, ref.current?.selectionStart ?? s.text.length);
    focusBox();
  };
  useLayoutEffect(() => {
    if (ref.current) fit(ref.current);
  }, [s.text]);
  // the keyboard given for this tab (it came in sight, the new-tab key pressed on it): its box
  useEffect(() => {
    if (s.tab.tab) requestAnimationFrame(focusBox);
  }, [s.tab.tab, s.tab.focus]);
  return (
    <div className="nt-ask">
      <textarea
        ref={(n) => {
          ref.current = n;
          box = n;
        }}
        className="nt-text"
        rows={2}
        placeholder="Message a new actor"
        aria-label="Message a new actor"
        title="Enter to start a new actor · Shift+Enter for a new line"
        enterKeyHint="send"
        spellCheck
        value={s.text}
        disabled={!!s.busy && !attaching}
        readOnly={attaching}
        onChange={(ev) => typed(ev.currentTarget.value)}
        onPaste={(ev) => {
          const images = [...ev.clipboardData.files].filter((file) => file.type.startsWith("image/"));
          if (!images.length) return;
          ev.preventDefault();
          attach(images);
        }}
        onDragOver={(ev) => {
          if (ev.dataTransfer.types.includes("Files")) ev.preventDefault();
        }}
        onDrop={(ev) => {
          if (!ev.dataTransfer.types.includes("Files")) return;
          ev.preventDefault();
          attach([...ev.dataTransfer.files].filter((file) => file.type.startsWith("image/")));
        }}
        onKeyDown={(ev) => {
          if (ev.key === "Enter" && !ev.shiftKey && !ev.nativeEvent.isComposing) {
            ev.preventDefault();
            void send();
          }
        }}
      />
      <div className="nt-line">
        <input
          ref={picker}
          type="file"
          accept="image/png,image/jpeg,image/gif,image/webp"
          multiple
          hidden
          onChange={(ev) => {
            attach([...(ev.currentTarget.files ?? [])]);
            ev.currentTarget.value = "";
          }}
        />
        <button
          className="nt-chip bare"
          type="button"
          disabled={!s.tab.tab || !!s.busy}
          onClick={() => picker.current?.click()}
        >
          <StrokeIcon d={ICONS.attach} size={16} />
          <span className="lbl">Attach image</span>
          <Tip text="Attach an image, or paste or drop one in" />
        </button>
        {children}
        <button
          className="nt-send"
          type="button"
          aria-label="Start a new actor"
          disabled={!s.tab.tab || !!s.busy || !s.text.trim()}
          onClick={() => void send()}
        >
          <StrokeIcon d={ICONS.send} size={16} />
          <Tip text="Start a new actor · Enter" />
        </button>
      </div>
    </div>
  );
}
