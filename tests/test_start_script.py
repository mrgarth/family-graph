"""start.sh must run under macOS's /bin/bash 3.2 with set -u."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

START = Path(__file__).resolve().parents[1] / "start.sh"


def test_start_script_is_ascii():
    # Bash 3.2 reads "$NAME…" as one unbound variable name, so keep the script ASCII.
    text = START.read_text(encoding="utf-8")
    assert text.isascii(), [line for line in text.splitlines() if not line.isascii()]


def test_variables_are_braced_before_text():
    for number, line in enumerate(START.read_text().splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        assert not re.search(r"\$[A-Za-z_]\w*[^\w\s\"'/:)}\]-]", line), f"start.sh:{number}: brace the variable: {line}"


@pytest.mark.parametrize("shell", ["/bin/bash", "bash"])
def test_start_script_parses(shell):
    if shutil.which(shell) is None:
        pytest.skip(f"{shell} not available")
    result = subprocess.run([shell, "-n", str(START)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_start_script_waits_for_the_api():
    text = START.read_text()
    assert "/api/health" in text and "The API stopped" in text
