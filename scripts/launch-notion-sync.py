"""Run the scheduled sync with a console that is hidden from startup."""

import os
from pathlib import Path
import subprocess
import sys


def main() -> int:
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    startup = subprocess.STARTUPINFO(
        dwFlags=subprocess.STARTF_USESHOWWINDOW,
        wShowWindow=subprocess.SW_HIDE,
    )
    # The sync script's native Python child inherits this already-hidden console.
    result = subprocess.run(
        [str(powershell), *sys.argv[1:]],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        startupinfo=startup,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
