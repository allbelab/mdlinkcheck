import subprocess
import sys
from pathlib import Path

import mdlinkcheck

SCRIPT = Path(__file__).resolve().parent.parent / "mdlinkcheck.py"


def write(folder, name, text):
    target = folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target


def problems_for(folder):
    all_problems = []
    cache = {}
    by_name = mdlinkcheck.index_files_by_name([folder])
    for md in mdlinkcheck.find_markdown_files([folder]):
        all_problems.extend(mdlinkcheck.check_file(md, folder, cache, by_name))
    return all_problems


def test_good_links_pass(tmp_path):
    write(tmp_path, "a.md", "# Title\n\nsee [b](b.md), [section](b.md#second-part), [self](#title) and [web](https://example.com/x.md)\n")
    write(tmp_path, "b.md", "# B\n\n## Second part\n")
    assert problems_for(tmp_path) == []


def test_missing_file_and_anchor_are_found(tmp_path):
    write(tmp_path, "a.md", "[gone](nope.md)\n[bad anchor](b.md#nothing)\n[bad self](#nothing)\n")
    write(tmp_path, "b.md", "# B\n")
    found = {(p["line"], p["problem"]) for p in problems_for(tmp_path)}
    assert found == {(1, "file not found"), (2, "anchor not found"), (3, "anchor not found")}


def test_query_string_is_cut_before_lookup(tmp_path):
    write(tmp_path, "a.md", "[plain](b.md?plain=1) and [with anchor](b.md?x=1#b)\n")
    write(tmp_path, "b.md", "# B\n")
    assert problems_for(tmp_path) == []


def test_code_blocks_and_inline_code_are_skipped(tmp_path):
    write(tmp_path, "a.md", "```\n[x](missing.md)\n```\n\nuse `[y](missing.md)` like that\n")
    assert problems_for(tmp_path) == []


def test_reference_links(tmp_path):
    write(tmp_path, "a.md", "[ok][one] and [bad][two] and [lost][three]\n\n[one]: b.md\n[two]: missing.md\n")
    write(tmp_path, "b.md", "# B\n")
    found = sorted(p["problem"] for p in problems_for(tmp_path))
    assert found == ["file not found", "reference has no definition"]


def test_duplicate_headings_get_numbered_anchors(tmp_path):
    write(tmp_path, "a.md", "[one](b.md#same) [two](b.md#same-1) [three](b.md#same-2)\n")
    write(tmp_path, "b.md", "# Same\n\n# Same\n")
    assert [p["link"] for p in problems_for(tmp_path)] == ["b.md#same-2"]


def test_github_slug_rules():
    assert mdlinkcheck.github_slug("Hello, World! (v2)") == "hello-world-v2"
    assert mdlinkcheck.github_slug("`code` and **bold**") == "code-and-bold"
    assert mdlinkcheck.github_slug("A [link](x.md) here") == "a-link-here"
    assert mdlinkcheck.github_slug("`BLUEPRINT_AUTOMERGE`") == "blueprint_automerge"
    assert mdlinkcheck.github_slug("some _emphasis_ here") == "some-emphasis-here"


def test_html_anchor_and_root_relative_links(tmp_path):
    write(tmp_path, "a.md", '[x](docs/b.md#custom) [y](/docs/b.md)\n')
    write(tmp_path, "docs/b.md", '<a name="custom"></a>\n# B\n')
    assert problems_for(tmp_path) == []


def test_percent_encoded_paths(tmp_path):
    write(tmp_path, "a.md", "[x](my%20file.md)\n")
    write(tmp_path, "my file.md", "# hi\n")
    assert problems_for(tmp_path) == []


def test_cli_exit_codes(tmp_path):
    write(tmp_path, "a.md", "[gone](nope.md)\n")
    broken = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True, text=True)
    assert broken.returncode == 1
    assert "file not found: nope.md" in broken.stdout
    write(tmp_path, "a.md", "fine\n")
    fine = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True, text=True)
    assert fine.returncode == 0
    missing = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "zzz")], capture_output=True, text=True)
    assert missing.returncode == 2


def test_inline_code_in_a_heading_still_counts_for_its_anchor(tmp_path):
    write(tmp_path, "a.md", "[x](#one-time-setup-put-wiki-on-path) [y](#3-hard-design--dogfood-hard-v1)\n\n### One-time setup: put `wiki` on PATH\n\n## 3. Hard design \u2014 `dogfood-hard` v1\n")
    assert problems_for(tmp_path) == []


def test_suggests_the_only_file_with_that_name(tmp_path):
    write(tmp_path, ".github/workflows/README.md", "[guide](../../docs/GUIDE.md)\n")
    write(tmp_path, "docs/deployment/GUIDE.md", "# guide\n")
    (problem,) = problems_for(tmp_path)
    assert problem["suggestion"] == "../../docs/deployment/GUIDE.md"


def test_no_suggestion_when_the_name_is_ambiguous(tmp_path):
    write(tmp_path, "a.md", "[guide](missing/GUIDE.md)\n")
    write(tmp_path, "x/GUIDE.md", "# one\n")
    write(tmp_path, "y/GUIDE.md", "# two\n")
    (problem,) = problems_for(tmp_path)
    assert "suggestion" not in problem


def test_site_routes_flag_skips_root_links(tmp_path):
    write(tmp_path, "a.md", "[route](/getting-started)\n")
    with_routes = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), "--site-routes"], capture_output=True, text=True)
    without = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True, text=True)
    assert with_routes.returncode == 0
    assert without.returncode == 1


def test_html_images_and_links_are_checked(tmp_path):
    write(tmp_path, "a.md", '<p align="center"><img src="docs/missing.png" width="80"></p>\n<a href="b.md#top">ok</a> <a href="https://example.com/x">web</a>\n<img src="docs/there.png">\n')
    write(tmp_path, "b.md", '# Top\n')
    write(tmp_path, "docs/there.png", "x")
    found = problems_for(tmp_path)
    assert [(p["line"], p["link"]) for p in found] == [(1, "docs/missing.png")]


def test_angle_brackets_inside_code_stay_in_the_anchor():
    assert mdlinkcheck.github_slug("A failure: `failed with <class>`") == "a-failure-failed-with-class"
    assert mdlinkcheck.github_slug("Text <b>bold</b> here") == "text-bold-here"
