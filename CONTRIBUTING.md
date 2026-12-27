# Contributing to ProofPick RAW

Use the generated practice data for reports. Include the command, Python version, operating system, expected result and actual output. Tamil and English are welcome. Remove personal paths, card identifiers and names. Never upload client photos, manifests, XMP files or real pick lists.

Keep the CLI standard-library only. Preserve the read-only plan, strict collision handling and no-overwrite rule. Add a regression test for each matching or copying change. The sample data uses placeholder bytes so tests can run offline.

From a clean checkout, run the following.

```sh
python -m unittest -v
python proofpick.py --help
```

To check the optional walkthrough in an isolated Python environment, install Playwright and Chromium, then run the browser check.

```sh
python -m pip install playwright
python -m playwright install chromium
python test_demo.py
```

Alternatively, point the CHROME_BIN environment variable at a locally installed Chromium executable. The browser check starts a temporary loopback server for the download check and compares the two example outcomes with actual CLI packs. Check keyboard focus and the reset button at 320px and desktop widths. Keep demo data local and update both language guides when commands change.
