# Contributing

Thanks for helping. A few ground rules keep the project useful and legally clean.

## Development setup

Requires Python 3.14.2 or newer (the same as Home Assistant).

```bash
python3.14 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
ruff check . && ruff format --check .
pytest
```

The engine runs without Home Assistant:

```bash
python tools/whatif_cli.py --date 2026-12-12 --scenarios s1,s2,s3
```

The first run takes about 10 minutes, because the CLI respects the data providers' rate limits.

## Rules

* **Never commit real provider data**, such as API responses, cached files or screenshots with
  prices. The providers' terms forbid redistribution. Test fixtures must be **synthetic**; see
  `tests/synthetic.py`.
* **Do not increase request rates** or remove caching. The pacing in `engine/api.py` is
  deliberate.
* Keep the integration free of telemetry and of any network host other than the two documented
  data providers.
* Changes to the model need a note in `docs/methodology.md`, and a test if they change results.
* User-facing text goes in `translations/en.json`. Swedish (`sv.json`) is welcome but optional.
* Every pull request must pass CI: ruff, pytest, hassfest and HACS validation.

## Licensing of contributions

By submitting a contribution you agree that it is licensed under the
[Apache License 2.0](LICENSE) (section 5 of the license), and you confirm that you have the
right to submit it.
