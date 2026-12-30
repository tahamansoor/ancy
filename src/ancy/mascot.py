"""Ancy's ant: small, busy, and able to carry things much bigger than itself."""

import time

from rich.text import Text

ANT = (
    r"  \_/  ",
    r" (o.o) ",
    r"--( )--",
    r" _/ \_ ",
)
NAME = (
    r" __ _ _ _  __ _  _ ",
    r"/ _` | ' \/ _| || |",
    r"\__,_|_||_\__|\_, |",
    r"              |__/ ",
)
GAP = "   "
WIDTH = len(ANT[0]) + len(GAP) + len(NAME[0])
ANTENNAE = (r"\oo/", "|oo|", "/oo\\", "|oo|")  # wiggled while thinking


def portrait() -> Text:
    """The ant beside the name. Colours come from the terminal's own palette."""
    art = Text()
    for ant, name in zip(ANT, NAME):
        art.append(ant, "yellow")
        art.append(GAP + name.rstrip() + "\n", "bold")
    art.rstrip()
    return art


class Thinking:
    """A one-line animation: Rich draws it again on every refresh."""

    def __rich__(self) -> Text:
        frame = ANTENNAE[int(time.monotonic() * 5) % len(ANTENNAE)]
        return Text.assemble((frame, "yellow"), (" thinking", "dim"))
