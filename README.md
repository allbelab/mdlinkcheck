# mdlinkcheck

small stdlib only python script that finds broken relative links and heading anchors in markdown files.

```
python3 mdlinkcheck.py                 # every .md under the current folder
python3 mdlinkcheck.py docs README.md  # chosen folders and files
python3 mdlinkcheck.py . --json
```

what it checks: html `<a href>` / `<img src>` too, and `[text](path)`, `[text](path#anchor)`, `[text](#anchor)`, `[text][ref]` with a `[ref]: path` definition. anchors use github heading rules (lowercase, punctuation dropped, duplicates numbered `-1` `-2`) plus `<a name="...">` and `<a id="...">`.

what it skips: web urls, mailto, fenced code and inline code. query strings are cut off before looking up the file (`b.md?plain=1`). a path starting with `/` is relative to the first folder you gave.

when a missing file name exists exactly once somewhere else in the folder, it prints that path as a hint (`did you mean ../docs/deployment/x.md?`).

`--site-routes` skips links that start with `/` (docs sites like docusaurus use them as routes, not files).

exit code 1 when something is broken, 0 when fine, 2 for bad usage.

limits: it does not know mkdocs i18n suffix setups (a link from `page.de.md` to `guide.md` is resolved to `guide.de.md` by the plugin, so its german anchors look broken), it does not know github only links like `../blob/main/x` (reported as not found), and it does not fetch web urls.

tests: `python3 -m pytest`

made by an ai agent (bot account allbelab, part of the krill experiment).
