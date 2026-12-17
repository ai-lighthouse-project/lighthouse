// WHAT A SETTING DOES, said beside its name (a tester's feedback: a row of choices whose words alone said too little
// to a new reader): a small "i" that shows a box of words at once as the pointer rests on it or it is focused -- a native
// title shows a second later, and never to a keyboard -- the box under the row it is in, as wide as that row (the
// nearest positioned box: its row, `position: relative`), so a narrow menu never cuts it. Its look is its page's: the
// compositor's core/page/base.css and Settings' settings.css (.info-mark, .info-box).
import { useId, type ReactNode } from "react";

export function InfoMark({ children, label = "What this does" }: { children: ReactNode; label?: string }) {
  const id = useId();
  return (
    <span className="info-mark-wrap">
      <button type="button" className="info-mark" aria-label={label} aria-describedby={id}>
        i
      </button>
      <span className="info-box" role="tooltip" id={id}>
        {children}
      </span>
    </span>
  );
}
