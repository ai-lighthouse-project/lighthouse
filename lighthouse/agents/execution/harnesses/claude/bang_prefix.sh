#!/bin/sh
# Claude Code's CLAUDE_CODE_SHELL_PREFIX for an agent with an executor (DESIGN.md, step 23; machine.py's module doc, "A
# command typed with !"): Claude Code runs a command its user types with ! itself, and every hook, through this, the
# command its one argument. One in the shape of Claude Code's script around a ! command (machine.py's SCRIPT_END) goes
# to the agent's executor (bang.py, the relay's /x/<agent>/shell); anything else -- a hook -- runs here as Claude Code
# runs it without a prefix (/bin/sh -c), or through the user's own prefix (LIGHTHOUSE_BANG_NEXT, its words as Claude Code
# splits it).
case "$1" in
  *" < /dev/null && pwd -P >| "*)
    if [ -n "$LIGHTHOUSE_BANG_URL" ]; then
      exec "${LIGHTHOUSE_BANG_PYTHON:-python3}" "${0%/*}/bang.py" "$1"
    fi ;;
esac
if [ -n "$LIGHTHOUSE_BANG_NEXT" ]; then
  exec $LIGHTHOUSE_BANG_NEXT "$1"
fi
case "$1" in
  *" < /dev/null && pwd -P >| "*) exec "${SHELL:-/bin/sh}" -c "$1" ;;    # (Claude Code's own: its user's shell)
esac
exec /bin/sh -c "$1"
