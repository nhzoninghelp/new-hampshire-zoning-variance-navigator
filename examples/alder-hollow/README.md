# Worked example: Alder Hollow (fictional)

Everything in this example is invented: the town of Alder Hollow, NH, 14 Quarry Brook Road,
Wrenfield Pond, the owners, Example Engineering LLC, the Board members, every case number and
every date (all in 2031 or earlier invented years). It does not describe any real case.

A homeowner asks to replace a roofed front porch with a two-story addition. The filing has ten of the
problems that commonly sink residential variance requests (see
`plugin/skills/variance-pitfalls/SKILL.md`); the Board denies the variance 4-1 and later denies
rehearing 3-2.

| | Narrative and Board | Correct |
|---|---|---|
| Existing building coverage | 1,650 sf (porch left out) | 1,940 sf (house 1,650 + roofed porch 290) |
| Proposed building coverage | 2,975 sf (uncovered deck counted) | 2,735 sf |
| Increase | "about 80%" | 795 sf = 41.0% |

## Build it

With the reading tools installed (`python3 tools/setup_reading_tools.py <data dir>`):

```
<venv>/bin/python tests/make_fixtures.py /tmp/alder/fx          # the documents (PDFs, SRT)
python3 tests/worked_example.py /tmp/alder/fx /tmp/alder/out     # Mode A and Mode B case folders
<venv>/bin/python tools/build_package.py /tmp/alder/out/mode-a --note "Mode A"
<venv>/bin/python tools/build_package.py /tmp/alder/out/mode-b --note "Mode B"
```

`tests/test_package.py` runs the same steps and checks that all ten planted problems are reported and
that a broken citation stops the export.
