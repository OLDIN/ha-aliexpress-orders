"""The pre-commit hygiene check: no cookie values and no real tracking numbers in git."""

from __future__ import annotations

from pathlib import Path

from tools.hygiene_check import check_files, main


def test_flags_cookie_value(tmp_path: Path) -> None:
    f = tmp_path / "a.txt"
    f.write_text("x\ncookie: _m_h5_tk=0123456789abcdef_1700000000000; a=b\n")  # hygiene: allow
    assert check_files([f], set()) == [(f, 2, "_m_h5_tk")]


def test_ignores_code_and_docs_mentions(tmp_path: Path) -> None:
    f = tmp_path / "a.py"
    f.write_text('jar.get("_m_h5_tk")\n# (`_m_h5_tk=`, `cookie2=`)\n')
    assert check_files([f], set()) == []


def test_flags_denied_value(tmp_path: Path) -> None:
    f = tmp_path / "b.json"
    f.write_text('{"mailNo": "RK999999999LV"}')
    assert check_files([f], {"RK999999999LV"}) == [(f, 1, "RK999999999LV")]


def test_fake_examples_pass(tmp_path: Path) -> None:
    f = tmp_path / "c.md"
    f.write_text("RK000000001LV AENM0000000003 20700000000001")
    assert check_files([f], set()) == []


def test_main_reads_deny_file_and_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / ".hygiene-deny").write_text("# real numbers\nRK999999999LV\n\n")
    bad = tmp_path / "d.txt"
    bad.write_text("parcel RK999999999LV\n")
    monkeypatch.chdir(tmp_path)
    assert main([str(bad)]) == 1
    out = capsys.readouterr().out
    assert "d.txt:1" in out
    assert "RK999999999LV" not in out  # the finding names the file and line, not the secret itself


def test_main_passes_clean_files(tmp_path: Path, monkeypatch) -> None:
    ok = tmp_path / "e.txt"
    ok.write_text("nothing here\n")
    monkeypatch.chdir(tmp_path)
    assert main([str(ok)]) == 0


def test_allow_marker_skips_line(tmp_path: Path) -> None:
    f = tmp_path / "f.py"
    f.write_text('raw = "_m_h5_tk=0123456789abcdef_1700000000000"  # hygiene: allow\n')
    assert check_files([f], set()) == []


def test_allow_marker_never_hides_denied_values(tmp_path: Path) -> None:
    f = tmp_path / "g.py"
    f.write_text('n = "RK999999999LV"  # hygiene: allow\n')
    assert check_files([f], {"RK999999999LV"}) == [(f, 1, "RK999999999LV")]
