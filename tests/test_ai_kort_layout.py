"""Emils v1.1044-skärmbild 2027-01-01: AI-kortet (gemensam adress)
såg trasigt ut och skärmtestet ifrågasattes med rätta.

1. AI-valknapparna klipptes (ChatGPT/Antigravity): kortet använde
   .seg, och mjuktemats .seg button {flex:1;white-space:nowrap;
   overflow:hidden} klämmer sex knappar på en rad. Kortet ska ha
   egen flex-rad med wrap, aldrig .seg.
2. Versionsraden "Du kör vX · senaste vY · tryck för att uppdatera"
   bröts i kolumner: mjuktemats .mini {display:inline-flex} gör
   textdelarna till flex-items. Knappen ska vara display:block.
3. MCP-adressen bröts mitt i ord ("plan/ner"): overflow-wrap:anywhere.
   Bryt bara vid snedstreck (<wbr>).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GW = (ROOT / "smartbox/static/ai_gateway.js").read_text()
APP = (ROOT / "ewapp/static/app.js").read_text()


def test_ai_kortet_anvander_aldrig_seg():
    assert 'class="seg"' not in GW
    assert "flex:1 1 28%" in GW  # AI-val: 3 per rad, wrap


def test_versionsraden_ar_block_inte_inline_flex():
    assert 'data-a="update" style="width:100%;margin-top:10px;display:block' in APP


def test_adressen_bryts_bara_vid_snedstreck():
    assert "overflow-wrap:anywhere" not in GW
    assert "<wbr>" in GW
