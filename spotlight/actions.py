"""The Actions list (">", Settings…, the cat's list) comes from a command palette script when
there is one: rofi/scripts/palette.py in the dotfiles, or `actions` in the config
(SPOTLIGHT_ACTIONS). Without it there are no actions; everything else works."""
import os
import sys

from config import ACTIONS

try:
    sys.path.insert(0, os.path.dirname(ACTIONS))
    import palette
except ImportError:
    class palette:  # noqa: N801   the same names, empty
        __file__ = None
        LISTED = os.devnull
        CONFIRM, SAYS = {}, {}
        group_of = staticmethod(lambda entry_id: None)
        run_entry = staticmethod(lambda entry: None)

HAS_ACTIONS = palette.__file__ is not None             # none: no ">" mode
