# Contributing

Contributions are welcome: fixes, reports from machines other than the Oracle Dual Boiler, and
corrections to the notes in `docs/`.

## How

1. Fork the repository and make a branch.
2. Make the change, with a test that fails without it.
3. Run the checks:

   ```bash
   pip install -e ".[dev,ble]"
   pytest -q
   ruff check src tests
   mypy src/sagecoffee
   ```

   `ruff` and `mypy` report a few findings that were there before this project. Add none.
4. Open a pull request that says what changed and how you checked it, including which machine
   model and firmware you tried it on, if any.

Only the maintainer can push to this repository. Everyone else contributes through pull
requests, or forks the project under its MIT licence.

## Reporting what works on another model

That is the most useful contribution there is. `sagectl doctor` prints a summary without serial
numbers. Open an issue with it, the model, and what you tried. `src/sagecoffee/profiles.py` is
where a model's facts go, each marked as tested, reported or taken from the vendor app.

## Rules

- **Nothing that identifies you or your machine.** No serial numbers, MAC addresses, pairing
  links or codes, account ids, tokens, e-mail addresses or home network details, in code,
  tests, issues, logs or commit messages. Use placeholders.
- **Nothing from the vendor.** No code, files, images or keys from the vendor's apps or
  firmware. Describe what the service and the machine do, in your own words.
- **Only your own machine and your own account.** Nothing that reaches other people's
  appliances or accounts, guesses codes, or works around a restriction the machine enforces.
- Tests do not reach the network.
- Facts in `docs/` say whether they were tried on a real machine.

By contributing you agree that your contribution is licensed under the MIT licence of this
project.
