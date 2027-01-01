"""Tests validating English and Italian Unix/Linux man pages and installer script."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from tabula.__main__ import build_parser

REPO_ROOT = Path(__file__).resolve().parent.parent
EN_MAN = REPO_ROOT / "man" / "man1" / "tabula.1"
IT_MAN = REPO_ROOT / "man" / "it" / "man1" / "tabula.1"
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-man.sh"


def test_man_pages_exist_and_cover_all_cli_options() -> None:
    assert EN_MAN.is_file(), f"Missing English man page: {EN_MAN}"
    assert IT_MAN.is_file(), f"Missing Italian man page: {IT_MAN}"

    en_text = EN_MAN.read_text(encoding="utf-8")
    it_text = IT_MAN.read_text(encoding="utf-8")

    # Canonical section headers
    for sec in (".SH NAME", ".SH SYNOPSIS", ".SH DESCRIPTION", ".SH OPTIONS", ".SH KEYBINDINGS", ".SH EXAMPLES"):
        assert sec in en_text
    for sec in (".SH NOME", ".SH SINOSSI", ".SH DESCRIZIONE", ".SH OPZIONI", ".SH SCORCIATOIE DA TASTIERA", ".SH ESEMPI"):
        assert sec in it_text

    # Verify every long CLI option from argparse is documented in both EN and IT man pages
    parser = build_parser()
    long_flags = [
        opt
        for action in parser._actions
        for opt in action.option_strings
        if opt.startswith("--")
    ]
    assert long_flags
    for flag in long_flags:
        roff_flag = flag.replace("-", r"\-")
        assert roff_flag in en_text, f"{flag} missing from English man page"
        assert roff_flag in it_text, f"{flag} missing from Italian man page"


def test_groff_renders_man_pages_with_zero_warnings() -> None:
    groff = shutil.which("groff")
    if groff is None:
        return

    for path, expected_word in ((EN_MAN, "Tabula"), (IT_MAN, "MODALITÀ")):
        proc = subprocess.run(
            [groff, "-Kutf8", "-ww", "-Tutf8", "-man", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"groff failed for {path}: {proc.stderr}"
        assert proc.stderr.strip() == "", f"groff warnings in {path}:\n{proc.stderr}"
        plain = re.sub(r".\x08", "", proc.stdout)
        assert expected_word in plain


def test_install_man_script_installs_and_uninstalls(tmp_path: Path) -> None:
    prefix = tmp_path / "local"
    res_install = subprocess.run(
        ["sh", str(INSTALL_SCRIPT), "--prefix", str(prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_install.returncode == 0, res_install.stderr
    en_gz = prefix / "share" / "man" / "man1" / "tabula.1.gz"
    it_gz = prefix / "share" / "man" / "it" / "man1" / "tabula.1.gz"
    assert en_gz.is_file() and en_gz.stat().st_size > 200
    assert it_gz.is_file() and it_gz.stat().st_size > 200

    res_uninstall = subprocess.run(
        ["sh", str(INSTALL_SCRIPT), "--uninstall", "--prefix", str(prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_uninstall.returncode == 0, res_uninstall.stderr
    assert not en_gz.exists()
    assert not it_gz.exists()
