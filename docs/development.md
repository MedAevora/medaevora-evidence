# Develop and test

Install the locked developer environment from the installation guide. Run source commands from the root. Use the installed wheel from a separate working directory to validate installability.

```sh
python -m unittest discover -s tests
python scripts/check_i18n.py
python scripts/smoke_i18n.py
python scripts/smoke_studio_v10.py
python scripts/readiness.py audit
python scripts/readiness.py verify
python scripts/readiness.py sbom
```

Browser tests require installed Playwright Chromium. The seven-route smoke also requires the optional R worker. The two Studio unit suites can run without R and skip unavailable model tests. The full historical suite requires the original development workspace and its legacy fixtures.

For a new locale, add an entry to static/locales/index.json plus a matching JSON dictionary. Keep canonical keys and HTML skeletons intact. Explicitly translate only display text. Never translate form identifiers, stored source data, study IDs or enum values sent to the API. Verify an English browser flow and the Chinese fallback. Review the untranslated inventory separately from catalog parity.
