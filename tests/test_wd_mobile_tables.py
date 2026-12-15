"""wd på mobil: ingen horisontell scroll (Emil 2026-12-15, "Ska aldrig behövas").

Pris-och-komfort-tabellen och Årets-förbrukning-tabellen låg i overflow-x:auto-
behållare och krävde sidscroll på telefon. Nu har de responsiva klasser i
style.css: fast kolumnlayout respektive kort per månad med data-label-etiketter.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
CSS = (ROOT / "webdashboard/static/style.css").read_text(encoding="utf-8")
I18N = (ROOT / "smartbox/i18n/i18n.js").read_text(encoding="utf-8")


def test_no_horizontal_scroll_container_in_webdashboard():
    for name in ("app.js", "style.css", "index.html", "charts.js"):
        text = (ROOT / "webdashboard/static" / name).read_text(encoding="utf-8")
        assert "overflow-x:auto" not in text.replace(" ", ""), name
        assert "overflow-x: auto" not in text, name


def test_tables_use_responsive_classes():
    assert 'class="datatable comforttable"' in APP
    assert 'class="datatable yeartable"' in APP
    assert ".comforttable { table-layout:fixed" in CSS
    assert ".yeartable td::before { content:attr(data-label)" in CSS


def test_year_table_cells_carry_labels_for_mobile_cards():
    for label in ("Använt", "Köpt", "Elbil", "Värmepump", "Varmvatten", "Spabad", "Övrigt", "Källa"):
        assert f'data-label="{label}"' in APP, label


def test_data_label_is_translated():
    assert '"data-label"' in I18N
