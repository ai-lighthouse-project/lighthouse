"""One read: what the agent's next model call gets, and how it is laid out.

    assembly.py         the read itself (`read_context`): which build it uses, the items in order, the group's
                        messages at their rows, and what it starts and waits for
    adoption.py         the build a read uses: a newer ready one laid out as sections (adopted), refused when it is
                        not smaller; where the word-for-word part starts
    left_out.py         over the limit: which agent steps become left-out notes; the newest rows that fit
    sections.py         a build's history sections, as text
    visibility.py       which of the group's other sessions a session is shown (groups, roles), and which of their
                        messages are the user's requests
    parallel.py         the other sessions' requests shown in place, their tasks, and the note when a group changes
    external_events.py  file-change notices and messages from a stream
    messages.py         the group's messages as made items: their names, and making one
"""
