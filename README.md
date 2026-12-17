# Fakturama Image-to-Cash

Turns one order image into a saved, verified **Order** and its linked, **paid Invoice** in
Fakturama 2.2.1, by driving the app's UI the way a person would. It follows the Order-first
flow of the take-home spec and the design in the plan.

> Work in progress: this README is completed at the end of the timebox.

## How it works (short)

1. **Extract** (`extract/`): Apple Vision OCR reads the image; a parser finds every value by
   its printed label. A second, independent OCR read (enlarged) must give identical data, and
   every line net and total is recomputed with `Decimal`. Any gap or disagreement stops the run
   **before** Fakturama is touched.
2. **Drive the UI** (`driver/`, the only macOS-specific code): toolbar, tabs and windows are
   found by name through the macOS Accessibility API; form fields and grid cells are found by
   OCR of their labels and column headers. No fixed coordinates: a position comes from the
   screenshot just taken, is used once, then discarded.
3. **Verify every step** (`verify/`): find, act, read back, compare. Three failed tries
   stop the run for manual review.

## Setup

Requirements: macOS (tested on Apple silicon), Python 3.13, Fakturama 2.2.1 with an English UI.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Give the app that runs the script (Terminal or VS Code) **Accessibility** and **Screen
Recording** permission in System Settings > Privacy & Security, then restart it.

## Run

```bash
.venv/bin/python run.py "path/to/SALES ORDER INPUT.png" --dry-run   # extract + checks only
.venv/bin/python run.py "path/to/SALES ORDER INPUT.png"             # full run
.venv/bin/python -m pytest                                          # tests
```

The golden test reads the order image from `ORDER_IMAGE` (default
`../reference/SALES ORDER INPUT.png`); the image is not committed.

Each run writes `runs/<timestamp>/log.txt` and screenshots. Exit code 0 = verified,
2 = stopped for manual review (reason in the log), 1 = error.

## Decisions and findings

| Topic | Decision / finding |
|---|---|
| UIA | The spec names Microsoft UI Automation; this was built on macOS, where the Accessibility API is the equivalent. Only `driver/` would change for Windows. |
| Extraction | OCR only, no LLM: deterministic, no API key, no data leaves the machine. Cross-checked by a second read plus arithmetic. |
| Typing | Fakturama (Java/SWT) ignores synthetic keystrokes, so text is **pasted** (the user's clipboard is restored). |
| Selected grid rows | White-on-blue text is invisible to plain OCR; grid screenshots are converted to high contrast first. A safety check refuses to count rows if row 1 is unreadable, instead of silently hitting row 2. |
| Two-line headers | "Unit net (EUR)" / "Line net (EUR)" do not OCR; they are identified as the columns right after "Unit" and "VAT", and the line-net arithmetic confirms the assignment. |
| Retina | Pixel/point scale is measured from every screenshot, not assumed. |

## Not done / next steps

_To be completed._

## If I had 3 more hours

_To be completed._
