# Studio

Work in a dedicated checkout with an isolated Python environment. Install the hash-locked wheel and build the UI before installing Studio as described in README.md. Do not add sibling source trees, editable SDKs or path injections. Studio owns desktop, templates, services and web. The SDK owns physics and replay.

Keep user profiles and keys outside version control. Run tests with temporary MEGUMI_HOME and loopback networking only. Do not put model credentials in logs. Rebuild and reinstall after source changes. Run python -I -m pytest -q, python -I smoke.py and the Windows build before release.

Run python -I bootstrap.py once before installation. All vendor files except an explicit lock manifest are ignored. Never commit generated SDK files or import another checkout. Recheck with python -I bootstrap.py --offline. Use a dedicated worktree and environment per agent.

The 1.0.0 wheel exposes intervention parsing only as megumi.runtime.adapter._parse_interventions. Recheck sandbox rejection, counterfactual requests and replay import when upgrading this pin. Use the public runtime.files.decode for YAML. Reserve separate MEGUMI_HOME profiles for simultaneous desktop sessions and keep MEGUMI_PORT=0.
