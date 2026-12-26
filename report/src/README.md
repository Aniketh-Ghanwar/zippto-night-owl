# Report sources

- `cover.html` - the cover page (HTML, rendered to PDF via Playwright)
- `build_report.py` - builds the report body (ReportLab) and merges the cover
- `build_memo.py` - builds the one-page CFO memo

The build scripts read all numbers live from `../outputs/` so the PDF and the
analysis cannot drift apart. Run from the repo root:

    python report/src/build_report.py
    python report/src/build_memo.py
