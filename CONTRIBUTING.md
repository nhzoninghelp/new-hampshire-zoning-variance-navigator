# Contributing

Thank you for helping. The most useful contributions are corrections and additions to a
town's sources.

## Adding or correcting a town

Each town is one JSON file in `server/registry/towns/`. Look at an existing town that
uses the same website platform and copy its structure. Before opening a pull request:

1. Check that every address is the town's official source and opens without signing in.
2. Read each site's robots.txt. If it does not allow automated reading, set the source to a
   link only (`"automation": "link_only"` or the `manual` adapter) and say why in a note.
3. Set `last_verified` to the date you checked.
4. Run the tests (below).

## Changing code

- The server and library use only the Python standard library. Optional reading tools live in
  `tools/` and are installed into the data folder only.
- Every tool is read-only. Do not add anything that files, sends, posts, signs in or submits
  forms.
- Text in `plugin/` must pass the Claude directory's automatic check
  (`tests/test_plugin_policy.py`): no web addresses outside the plugin README and the address
  fields of plugin.json, no commands, file paths, code blocks or file names with endings. Put
  anything a skill needs to look up into a connector tool instead.
- Tests and examples use invented data only: fictional towns, addresses, parcels and people,
  with dates in invented years such as 2031. Never use a real person's case.

- The website is in `site/` (static pages for Cloudflare Pages). After editing a page or
  PRIVACY.md, run `python3 scripts/build_site.py` to refresh the privacy page, the Markdown
  copies, `llms.txt`, `llms-full.txt` and the sitemap (the pre-commit hook checks this).

Run the tests:

```
python3 -m unittest discover -s tests
node --test tests/
```

Some tests need the optional reading tools and are skipped without them. The Node tests cover
the contact form Worker in `contact-worker/` (plain JavaScript, no dependencies).

## Privacy hooks

The repository has pre-commit and commit-message hooks (`.githooks/`) that scan for personal
data. Enable them with `git config core.hooksPath .githooks`.

## Questions

info@nhzoninghelp.com
