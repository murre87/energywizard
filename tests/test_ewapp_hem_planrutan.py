"""Hem-fliken: beslutstexten (planrutan) göms eller klipps aldrig. Batch 1
(2026-12-09) ersatte t4/t5-krympningen: Hem scrollar i stället för att fit()
gömmer beslutsrader eller letterboxar "Just nu"-flödet."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "ewapp" / "static" / "stram.css").read_text(encoding="utf-8")


def test_plannow_is_never_hidden_as_a_whole_at_large_text():
    assert not re.search(r"\.page\.t[45][^{]*\.plannow\s*\{\s*display\s*:\s*none", CSS)


def test_decision_rows_are_never_hidden_or_clamped():
    assert not re.search(r"\.plannow[^{]*\{[^}]*display\s*:\s*none", CSS)
    assert not re.search(r"\.pnrow[^{]*\{[^}]*line-clamp", CSS)
