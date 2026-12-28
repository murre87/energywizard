"""config_watch-signaturen: en atomisk omskrivning med samma storlek och tidsstämpel ska ändå märkas via inode
(larsfrisk/energywizard 2026-12-28)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import config_watch  # noqa: E402


def test_atomisk_omskrivning_marks_via_inode(tmp_path):
    p = tmp_path / "house_config.yaml"
    p.write_text("a: 1\n", encoding="utf-8")
    before = config_watch._signature(str(p))
    assert config_watch.changed(str(p), before) is None             # orörd fil: ingen omstart
    q = tmp_path / "ny.yaml"
    q.write_text("a: 2\n", encoding="utf-8")                        # samma storlek
    os.utime(q, ns=(before[0], before[0]))                          # samma tidsstämpel
    os.replace(q, p)                                                # atomisk omskrivning: ny inode
    assert config_watch.changed(str(p), before) is not None
    assert config_watch.changed(str(tmp_path / "saknas.yaml"), before) is None   # försvunnen fil räknas inte
