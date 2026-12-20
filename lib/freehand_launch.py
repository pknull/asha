"""Supervise a native Freehand TUI only to restore its terminal on startup failure."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import termios


def main():
    directory = Path(sys.argv[1])
    previous = termios.tcgetattr(0) if os.isatty(0) else None
    process = None
    def forward(signum, _frame):
        if process is not None:
            process.send_signal(signum)
    # The native process receives terminal SIGINT itself. The supervisor must
    # not quit when the person interrupts one command but keeps the TUI open.
    signal.signal(signal.SIGINT, lambda *_: None)
    signal.signal(signal.SIGTERM, forward)
    try:
        process = subprocess.Popen(sys.argv[2:])
        result = process.wait()
        error = directory / "startup-error"
        if error.is_file():
            print(error.read_text()[:2000].strip(), file=sys.stderr)
            return 1
        return result if result >= 0 else 128 - result
    finally:
        if previous is not None:
            termios.tcsetattr(0, termios.TCSADRAIN, previous)
        shutil.rmtree(directory)


if __name__ == "__main__":
    sys.exit(main())
