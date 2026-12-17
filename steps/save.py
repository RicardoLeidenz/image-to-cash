"""Save the editor in front and prove the save (plan: "a save counts only when proven").

Proof here: the editor's tab loses its asterisk (and a new record's tab
loses its "New ..." title). Any extra window (pop-up) is logged and stops
the run: we don't click through messages we haven't seen before. The final
proof, as the plan says, is selecting or reopening the record later.
"""
import logging

from driver import app
from driver.wait import wait_until
from review import ManualReview

log = logging.getLogger("save")


def save(tab_contains):
    tabs = [t for t in app.find(role="AXRadioButton") if tab_contains in app.ax_name(t)]
    if len(tabs) != 1:
        raise ManualReview(f"Save: expected one tab containing {tab_contains!r}, open tabs: {app.tab_titles()}")
    tab = tabs[0]
    before = app.ax_name(tab)
    windows_before = len(app.window_titles())
    app.toolbar("Save")

    def saved():
        title = app.ax_name(tab)
        return title if title and not title.startswith("*") and not title.startswith("New ") else None

    title = wait_until(saved, timeout=6.0)
    if len(app.window_titles()) > windows_before:
        raise ManualReview(f"Save of {before!r} opened a pop-up: {app.window_titles()}")
    if not title:
        raise ManualReview(f"Save of {before!r} not confirmed: tab is still {app.ax_name(tab)!r}")
    log.info("saved %r -> tab %r", before, title)
    return title
