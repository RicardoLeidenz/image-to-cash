# Fakturama Image-to-Cash

Turns one order image into a saved, verified **Order** and its linked, **paid Invoice** in
[Fakturama](https://www.fakturama.info/) 2.2.1, a desktop invoicing app, by driving its UI the
way a person would. No fixed coordinates, no database writes, and no LLM at runtime: when a
value cannot be verified, the run stops instead of guessing.

**Built with:** Python, the macOS Accessibility API (pyobjc), Apple Vision OCR, `Decimal`, pytest.

[![Full run at 10x speed: order image to paid invoice](docs/demo.gif)](docs/demo.mp4)

*A full run on a fresh workspace at 10x speed. [Real-time video (5 min 16 s)](docs/demo.mp4).*

**Background.** This started as a timeboxed engineering take-home: a plan
(the plan), then the implementation. "The spec" below means
that assignment, and "spec 3.5" is a step number in it. The spec itself is not included. All
names, addresses and orders shown are sample data.

**Result.** On a fresh Fakturama workspace, one run takes about 5 minutes. It creates the
payment method, the Debtor (with separate invoice and delivery addresses) and both Products,
then builds, saves and proves Order PO000001. It then creates Invoice INV000001 from it, marks
it paid (Bank Transfer, 2026-07-18, 678.30), saves it and proves it by reopening. A second run
with the same image stops at the duplicate guard. The last full runs passed both with a
full-screen window and starting from a narrow one (853 × 968 points), with no errors in
Fakturama's own error log.

**After submission (2026-12-21).** I tested four more order images of my own, run one after
another on the same workspace, so they reuse what earlier runs saved: a returning customer,
an existing customer with two addresses, a saved product at a different price, a second VAT
rate. All four now pass end to end. The fixes they needed are in one labelled commit; see
[Post-submission hardening](#post-submission-hardening-2026-12-21).

## How it works

1. **Extract** (`extract/`). Apple Vision OCR reads the image, and a parser finds every value
   by its printed label. A second, independent read (2× enlarged) must give the same data.
   Every line net, the totals and VAT are recomputed with `Decimal` and must match to the
   cent. Any gap or mismatch stops the run **before** Fakturama is touched.
2. **Drive the UI** (`driver/`, the only macOS-specific code).
   - The toolbar, menus, tabs and dialog buttons are found **by name** through the macOS
     Accessibility API, which plays the role UI Automation has on Windows.
   - Fakturama exposes no form fields, grid cells or totals to accessibility. These are found
     by **OCR of their labels and column headers** in a fresh screenshot.
   - Two icons (the address and product pickers) are found by **template match next to a
     label** ("Addresses", "Items").
   - Nothing uses fixed coordinates. A position comes from the screenshot just taken, is used
     once, and is thrown away.
3. **Verify every step** (`steps/`, one file per spec step). Each value is found, set, read
   back (clipboard for text fields and grid cells, OCR for totals and lists) and compared.
   Three failed tries stop the run for manual review. A save only counts once it is proven:
   the asterisk leaves the tab title, and the reopened record matches.

| Step | File | What is proven |
|---|---|---|
| 0 | `s0_guard.py` | No document with this Cust.Ref. exists yet, so a re-run never duplicates |
| 1 | `s1_open_order.py` | New Order: date, Cust.Ref., Net, With VAT read back; editor fully visible |
| 2 | `s2_debtor.py`, `create_debtor.py`, `payment_method.py` | Debtor selected by exact match, or created (payment method first) and selected back |
| 2b | `s2b_early_save.py` | Order saved once, then both address boxes copied and compared with the image |
| 3 | `s3_products.py`, `create_product.py`, `vat.py` | VAT reused only if named "VAT n%" with that value (spec 3.5); each Product selected or created; Qty, U.Price, Discount read back per cell; line VAT and Price checked |
| 4 | `s4_save_order.py`, `totals.py` | Totals checked, Order saved, listed exactly once, reopened, lines and totals read again; follow-up Invoice opened |
| 5 | `s5_invoice.py` | Copied fields, lines and totals checked; Bank Transfer, paid, date, value set; saved, listed once, Order still listed; reopened Invoice reads paid |

## Setup

You need macOS (tested on Apple silicon, macOS 15), Python 3.13 and Fakturama 2.2.1 with its
English UI.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Give the app that runs the script (Terminal or VS Code) **Accessibility** and **Screen
Recording** permission in System Settings > Privacy & Security, then restart that app.

Use a fresh or backed-up Fakturama workspace. The run only uses the UI and never writes to
the database, but it does create real records.

## Run

```bash
.venv/bin/python run.py "path/to/SALES ORDER INPUT.png" --dry-run   # extract and check only
.venv/bin/python run.py "path/to/SALES ORDER INPUT.png"             # full run (Fakturama open)
.venv/bin/python -m pytest                                          # tests (no Fakturama needed)
.venv/bin/python tools/annotate.py runs/<timestamp>                 # rebuild docs/screenshots
```

- Keep your hands off the mouse and keyboard while it runs. The script brings Fakturama to the
  front before each action.
- Each run writes `runs/<timestamp>/log.txt`, one plain line per action and its read-back,
  plus a screenshot of every step.
- Exit codes: 0 = Order and Invoice verified, 2 = stopped for manual review (the reason is the
  last log line), 1 = unexpected error.
- `--until N` stops after entry N of the step list in `steps/flow.py` (0 = guard … 6 = invoice;
  2b is entry 3).
- The order image is not in the repository. The golden test reads it from `ORDER_IMAGE`
  (default `../reference/SALES ORDER INPUT.png`) and is skipped if it is missing.

## Screenshots

Annotated screenshots from the narrow-window run, made by `tools/annotate.py` from the run's
own screenshots. Red boxes mark the values that were checked.

1. [Narrow window: editor cut off, so the run enlarges it](docs/screenshots/01_narrow_window_cut_off.png)
2. [Order header set and read back](docs/screenshots/02_order_header.png)
3. [New Debtor with a separate delivery address](docs/screenshots/03_new_debtor_delivery_address.png)
4. [Order saved once, addresses compared](docs/screenshots/04_order_addresses_checked.png)
5. [Order lines and totals after reopening](docs/screenshots/05_order_lines.png)
6. [Totals checked before saving](docs/screenshots/06_order_totals.png)
7. [Documents: exactly one Order](docs/screenshots/07_documents_order.png)
8. [Invoice created from "Create a follow-up document"](docs/screenshots/08_follow_up_invoice.png)
9. [Invoice paid: method, date, value](docs/screenshots/09_invoice_paid.png)
10. [Documents: exactly one Invoice](docs/screenshots/10_documents_invoice.png)
11. [Reopened Invoice still paid](docs/screenshots/11_reopened_invoice_paid.png)

## Decisions

| Topic | Decision |
|---|---|
| UIA on macOS | The spec names Microsoft UI Automation. I built on macOS, where the Accessibility API does the same job. Only `driver/` talks to the OS, so Windows needs a new driver, not a new workflow. |
| No LLM | OCR plus a label-anchored parser instead of a vision model. It is deterministic, needs no API key, and no data leaves the machine. The cross-check is two independent reads plus arithmetic. |
| Typing | Fakturama (Java/SWT) ignores synthetic Unicode keystrokes, so text is **pasted**. The user's clipboard is saved first and restored at the end. Native pop-up menus are driven by key codes. |
| Read-back | Text fields and grid cells are read through the clipboard (select all, copy, compare as numbers or dates). Totals, lists and pop-ups cannot be copied and are read by OCR, enlarged when the text is small. |
| Stop, don't guess | Two possible Debtors, Products, VAT rates or payment methods, a cut-off name that matches more than one entry, or a value that will not read back all stop the run with the reason logged. |
| Image price wins | Line prices are always typed from the image, never taken from the product master. |
| Currency | Fakturama shows `$`, the image `EUR`. Amounts are compared as numbers, not symbols. |

## Fakturama findings (and what the code does about them)

- **Saving the Order can crash.** Fakturama 2.2.1 throws a `NullPointerException` in
  `DocumentEditor.doSave` when an Order's address box was copied from before its first save.
  So the Order is saved once right after the Debtor is chosen (step 2b), and only then are the
  addresses read. That means **two saves** instead of the spec's single save. The second save
  in step 4 is the one that gets proven.
- **Copying from a list crashes too** (`copiedCells is null`). List values are therefore read
  by OCR and never copied.
- **Leftover modifier keys.** A Cmd from Cmd+V rode along on the next synthetic click and
  turned it into a Cmd-click, which toggled list rows instead of selecting them. Every mouse
  event now carries explicit "no modifier" flags.
- **Payment method before Debtor.** The Debtor editor loads its payment list only when it
  opens, so a missing payment method is created first.
- **Delivery site name.** The Order's delivery box shows company and contact, not the
  Debtor's "additional name" ("Northstar Office Warehouse"). The street, ZIP and city are
  checked, and the missing site name is logged as a warning.
- **Pickers.** The product picker accepts a single search result by itself. The follow-up
  Invoice must come from "Create a follow-up document", not the toolbar's Invoice button.
- **Cut-off names.** Lists and pop-ups cut long names ("Bank Tran…"). A prefix match is
  accepted only if no other entry shares the prefix. The payment method is proven by the
  check mark in the open menu.
- **Narrow windows.** The editor does not scroll sideways: in a narrow window (tested at 853
  points wide) the grid's Price column and the follow-up panel cannot be reached at all. Step 1 checks the
  whole editor is visible and otherwise enlarges the window once (logged). The Documents list
  opens as a panel floating over the editor, so it is hidden after use. A dialog that sticks
  out past the main window is included in a window screenshot, so screenshots cover the
  union of Fakturama's windows as a screen region. As a safety net, any click outside
  Fakturama's own windows is refused.
- **Documents list.** Fakturama opens it in whatever shape it likes: a narrow column with cut-off
  numbers, or a strip along the bottom that hides when the focus moves. So it is always
  maximized while it is read, then restored, and the editor is maximized again.
- **Returning customers.** Opening a document of a customer with an earlier Invoice shows an
  "Information" notice ("... has already ordered 1 times in the past") that blocks the editor.
  Only this known notice is closed (its text is logged); any other one stops the run.
- **Defaults are wrong for this order**, as the plan expected: a new Order starts as
  Gross, and ticking "paid" fills in the full total by itself. Net, the payment method, the
  date and the value are all set explicitly and read back.


## Not done

- **Crash resume.** A re-run stops at the duplicate guard instead of continuing a half-done
  Order. The person has to finish or delete it.
- **Other payment states.** Only PAID is handled (the value set is the gross total); any other
  status stops the run, and partial payments are not supported. Payment methods outside the
  spec's mapping cannot be created.
- **Other order shapes.** The parser targets this image's layout. Non-zero shipping,
  document-level discounts, Gross orders and multi-page orders are not handled; the totals
  check would stop the run.
- **Windows / UIA driver.** Only the macOS driver exists.
- **Fakturama's error panel** is not read during the run. Unexpected windows during a save
  stop the run, and the reopened record decides.

## Next steps

1. **Run it on Windows.** Write the UIA driver (`driver/` only) and find out whether UIA
   exposes the form fields and grid that macOS accessibility hides. If it does, much of the
   OCR work becomes exact lookups. This is the biggest open question from the plan.
2. **Resume instead of stop.** Write a small checkpoint file after each proven step (the
   Order number, the created records), and teach the guard to continue from the last proven
   step instead of stopping.
3. **More inputs.** Test order images with another layout, shipping costs, an unpaid order or
   several pages, and add them as golden tests. So far the parser has seen five images, all
   with the same layout.
4. **Speed.** A run takes about 5 minutes, much of it spent on full-screen OCR. Reading only
   the region around the expected label is the obvious next speed-up.

## Post-submission hardening (2026-12-21)

Four extra order images, run in a row on one workspace, plus a fresh-workspace run of the
original. Each problem below stopped a run (the program refused to guess) or, for the
delivery address, was found while reading the code. In the runs I checked, no wrong value
was saved; a stop could leave an unfinished Order to delete by hand (no resume yet). Each
fix was replayed on the saved screenshots of earlier runs before it was trusted.

| Problem | Fix |
|---|---|
| Two 19% VAT rates ("VAT 19%", "MwSt. 19%") | Spec 3.5 rule: exact name "VAT n%" and value n% |
| A Debtor whose main address is the delivery address would look like a conflict | The picker row's ZIP and City are compared with the address its "address type" names; the Order shows "Invoice addr." or "Delivery addr." |
| Fakturama's "already ordered" notice blocked the reopened Order | Known notice closed with OK and logged; any other notice stops |
| OCR misreads: "PO000006" as "9000000d", "$458.00" as "$458.001" | Document numbers and prices must have their shape; else the cell is read again at other sizes, and still compared exactly |
| Labels missed or garbled by the full-page read ("Discount", "VAT", "Search:", "Description", "Create a follow-up document") | Enlarged reads of the area that must hold them (totals block, header row, around the anchor label) |
| A grid header or "Total" inside "Total Net" taken for a totals label | Totals labels only from the totals block; a label is never part of its anchor |
| A last name touching a column divider was dropped ("Hoffmann"), so a known Debtor looked like a conflict | A lone word crossing a column border is placed by its centre |
| A toolbar icon counted as a payment-method row | List rows must have text in the Name column |
| OCR reads "y" as "v" in labels ("Citv", "Countrv") | Label lookups treat y and v alike; data comparisons stay strict |
| A product name cut off in the picker ("CHR-ERG...") | Accepted only as a prefix of the SKU, then proven by the Order line's Item No. |

## Repository layout

```
run.py            command line: extract, check, run the flow
review.py         ManualReview: the one way to stop a run
extract/          OCR, parser, data model, cross-checks
driver/           macOS only: app/accessibility, screenshots, OCR finders, input,
                  clipboard, form fields, grid cells, dialog lists, icons
steps/            one file per spec step, plus creation branches and shared checks
tests/            golden extraction test, arithmetic failure cases, OCR label and
                  matching rules (VAT, Debtor rows, dialog cells)
spikes/           first prototype, the riskiest part (edit and read back a grid cell)
tools/annotate.py builds docs/screenshots from a run folder
assets/icons/     the small icon templates
docs/             plan, demo video and annotated screenshots
```
