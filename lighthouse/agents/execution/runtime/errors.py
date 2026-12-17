"""What the runtime refuses, the page shows the text of (sessions.py's names for them, as callers have them:
`sessions.SessionError`, `sessions.NotAtBox`): SessionError the model's (model/errors.py: organization refuses with it
too), NotAtBox the runtime's own. Every module of the runtime raises them."""

from lighthouse.agents.model.errors import SessionError as SessionError


class NotAtBox(SessionError):
    """A message the session's terminal cannot take now: something other than its message box, empty, has the keys --
    `box`, what (harness_kit's Box: HOLDS, AWAY). The page points to the terminal."""

    def __init__(self, text: str, box: str):
        super().__init__(text)
        self.box = box
