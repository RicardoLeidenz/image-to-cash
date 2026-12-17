"""Block 1 spike: can we edit and read back a grid cell without fixed positions?

With a saved test order open in front:
  1. read Qty. in row 1 (clipboard), remember it
  2. set it to 3, read back, compare as numbers
  3. resize the window through accessibility, find the cell again, set 4, read back
  4. restore the original value and the window size
The order is left unsaved (tab shows *): close it without saving afterwards.

Run: python -m spikes.grid_spike
"""
import time

from ApplicationServices import AXUIElementSetAttributeValue, AXValueCreate, kAXValueCGSizeType
import Quartz

from driver import app, clipboard, grid, ocr_find, screen

OUT = "runs/spike"


def resize_main_window(width, height):
    win = app.main_window()
    size = AXValueCreate(kAXValueCGSizeType, Quartz.CGSize(width, height))
    AXUIElementSetAttributeValue(win, "AXSize", size)
    time.sleep(0.8)


def qty_row1(shot_name):
    shot = screen.capture(out_dir=OUT, name=shot_name)
    texts = grid.grid_texts(shot)
    point = grid.cell_point(shot, texts, "Qty.", 1)
    print(f"  window at ({shot.win_x:.0f},{shot.win_y:.0f}), scale {shot.scale}, Qty row 1 at {point[0]:.0f},{point[1]:.0f} pt")
    return point


def main():
    app.check_permissions()
    app.activate()
    original_frame = app.frame(app.main_window())
    print("Main window frame (pt):", original_frame)

    with clipboard.Preserved():
        print("1) read current value")
        original = grid.read_cell(qty_row1("1_before"))
        print("   Qty row 1 =", repr(original))
        if grid.to_decimal(original) is None:
            raise SystemExit("FAIL: could not read row 1 Qty through the clipboard")

        print("2) set 3 at current size")
        got = grid.set_and_verify("Qty.", 1, "3", shot_dir=OUT)
        print("   read back", repr(got), "OK")

        print("3) resize window, set 4")
        resize_main_window(1200, 800)
        qty_row1("3_resized")
        got = grid.set_and_verify("Qty.", 1, "4", shot_dir=OUT)
        print("   read back", repr(got), "OK")

        print("4) restore original value and window size")
        grid.set_and_verify("Qty.", 1, str(grid.to_decimal(original)), shot_dir=OUT)
        resize_main_window(original_frame[2], original_frame[3])

    print("\nPASS: grid cell found by header text, edited and read back at two window sizes.")
    print("The order tab is now unsaved (*): close it WITHOUT saving.")


if __name__ == "__main__":
    main()
