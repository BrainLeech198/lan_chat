"""Run from the repository root with python -m build.check_browser."""
import subprocess

from lan_chat import smoke
from lan_chat.ports import bind_port


def browser(host):
    subprocess.run(["node", "build/check_chat.cjs", "http://" + host], check=True, timeout=90)


if __name__ == "__main__":
    smoke.check(bind_port, browser)
