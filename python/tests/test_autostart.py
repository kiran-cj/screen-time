"""The Start with Windows command must work from any folder, as Windows runs it from System32."""

import os
import subprocess
import sys

from screentime import autostart


def test_launch_code_runs_from_another_working_directory(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    result = subprocess.run(
        [sys.executable, "-c", autostart.launch_code(), "--help"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "screen time tracker" in result.stdout.lower()


def test_command_quotes_the_interpreter_and_the_code():
    cmd = autostart.command()
    assert cmd.startswith('"')
    assert ' -c "import sys; sys.path.insert(0, ' in cmd
    assert cmd.endswith('sys.exit(main())"')
