# Studio

Work in a dedicated checkout with an isolated Python environment. Install the hash-locked wheel and build the UI before installing Studio as described in README.md. Do not add sibling source trees, editable SDKs or path injections. Studio owns desktop, templates, services and web. The SDK owns physics and replay.

Keep user profiles and keys outside version control. Run tests with temporary MEGUMI_HOME and loopback networking only. Do not put model credentials in logs. Rebuild and reinstall after source changes. Run python -I -m pytest -q, python -I smoke.py and the Windows build before release.
