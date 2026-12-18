"""Exercise the installed application against the compiled UI in a temporary profile."""
import os
from pathlib import Path
import subprocess
import tempfile

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="studio-smoke-") as home:
        os.environ["MEGUMI_HOME"] = home
        from megumi_studio.desktop.app import free_port, start_server, wait_for_listener, stop
        port = free_port(0)
        server, thread = start_server(port)
        try:
            if not wait_for_listener(server, thread):
                raise RuntimeError("Studio server failed to bind")
            subprocess.run(["node", "check.mjs", f"http://127.0.0.1:{port}"],
                           cwd=Path(__file__).resolve().parent / "megumi_studio/web",
                           timeout=420, check=True)
        finally:
            stop(server, thread)
