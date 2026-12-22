"""Text matching: dash/space variants, and the y/v OCR confusion for labels only."""
import pytest

from driver.form import label
from driver.ocr_find import Text, find, label_key, norm


def test_dash_and_space_variants_match():
    assert norm("ZIP - City") == norm("ZIP-City") == norm("ZIP – City")


def test_label_with_y_read_as_v_is_found():
    texts = [Text("ZIP - Citv", 0, 0, 10, 10), Text("Countrv", 0, 20, 10, 10)]
    assert [t.text for t in find(texts, "ZIP - City")] == ["ZIP - Citv"]
    assert [t.text for t in find(texts, "Country")] == ["Countrv"]


def test_data_comparison_stays_strict():
    assert norm("Maver") != norm("Mayer")
    assert label_key("Maver") == label_key("Mayer")


def test_other_misreads_still_do_not_match():
    assert label_key("ZIP - Clty") != label_key("ZIP - City")


def test_overlapping_reads_differing_by_y_v_count_once():
    from driver.ocr_find import dedupe
    texts = [Text("Country", 100, 100, 60, 20), Text("Countrv", 101, 100, 60, 20)]
    assert len(dedupe(texts)) == 1
    assert len(find(dedupe(texts), "Country")) == 1


def test_cut_off_item_number():
    from steps.s3_products import _cut_prefix
    assert _cut_prefix("CHR-ERG...") == "CHR-ERG"
    assert _cut_prefix("CHR-ERG…") == "CHR-ERG"
    assert _cut_prefix("CHR-ERG-01") is None


def _total_net():
    # the line and its two words, as OCR returns them
    return [Text("Total Net", 100, 100, 80, 20), Text("Total", 100, 100, 40, 20, is_word=True),
            Text("Net", 150, 100, 30, 20, is_word=True)]


def test_label_is_never_part_of_its_anchor():
    standalone = Text("Total", 100, 260, 40, 20)
    assert label(_total_net() + [standalone], "Total", near="Total Net") is standalone


def test_only_hit_inside_anchor_raises():
    with pytest.raises(LookupError):
        label(_total_net(), "Total", near="Total Net")


def test_two_hits_on_one_row_take_the_left_one():
    # the Product's VAT pop-up shows "VAT 19%" right of its "VAT" label
    vat_label = Text("VAT", 100, 300, 30, 20)
    texts = _total_net() + [vat_label, Text("VAT 19%", 300, 300, 70, 20),
                            Text("VAT", 300, 300, 30, 20, is_word=True), Text("19%", 340, 300, 30, 20, is_word=True)]
    assert label(texts, "VAT", near="Total Net") is vat_label
