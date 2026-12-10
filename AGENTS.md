# AGENTS.md — sagecoffee

Async Python client and `sagectl` CLI for the Sage/Breville coffee machine cloud. Built on
`simonjgreen/sagecoffee` and developed on its own; the Home Assistant integration that uses it
is the sibling repository `b0dea/sageha`.

- Read `CREDITS.md` first: what this project adds and where each part came from. Keep its
  table current. No pull requests go to the original; its later fixes are brought in by hand,
  which stays easy while its code is not moved or reformatted without need.
- Model-specific facts live in `src/sagecoffee/profiles.py`, each marked tested, reported or
  app. Only a fact tried on a real machine is enforced; the rest is information.
- How linking a machine without the vendor app works: `docs/pairing.md`. What the cloud
  offers and its traps: `docs/api.md`.
- Public wording: describe what the service and the machine do, for interoperability. No
  account of how the vendor's app was examined, no names from inside it, no vendor files.
- This repository is public. Nothing that describes one person's home, network, devices or
  location goes into it, in files or commit messages; use placeholders in logs and examples.
- Checks: `.venv/bin/pytest -q`, `.venv/bin/ruff check src tests`, `.venv/bin/mypy src/sagecoffee`.
  `ruff` and `mypy` report errors that predate this project; add none.
- Tests must not reach the network. A client whose stream is not being read opens a real
  connection to read state: give test clients `_ws_client = MagicMock(is_listening=True)`.
- Releases are git tags (`vX.Y.Z`, the version comes from the tag). Nothing is published to
  PyPI.
- A library change the integration needs: tag here, then move the pin in the integration's
  `manifest.json` and `requirements-test.txt` to that tag's commit.
- Serial numbers, MAC addresses, pairing codes and logins never go into files, logs, commits
  or issues.
