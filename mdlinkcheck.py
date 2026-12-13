# mdlinkcheck: find broken relative links and heading anchors in markdown files. stdlib only.
# usage: python3 mdlinkcheck.py [folder or files...] [--json] [--site-routes]
# --site-routes skips links that start with / (docs sites like docusaurus use them as routes, not files)
# checks: [text](path), [text](path#anchor), [text](#anchor), reference style [text][ref] with [ref]: path,
# and html <a href>, <img src>, <source src>, <link href> written inside the markdown
# skips: http(s) mailto and other urls, fenced code blocks and inline code
# query strings (file.md?plain=1) are cut off before the file is looked up
# when a missing file name exists exactly once elsewhere in the folder it suggests that path
# exit code 0 = all fine, 1 = broken links found, 2 = bad usage

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

SKIPPED_FOLDERS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "vendor"}
INLINE_LINK = re.compile(r"(?<!\\)!?\[(?:[^\]\\]|\\.)*\]\(\s*(<[^>]*>|[^)\s]*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
REFERENCE_USE = re.compile(r"(?<!\\)!?\[(?:[^\]\\]|\\.)*\]\[([^\]]*)\]")
REFERENCE_DEFINITION = re.compile(r"^ {0,3}\[([^\]]+)\]:\s*(<[^>]*>|\S+)", re.MULTILINE)
HTML_LINK = re.compile(r"""<(?:a|img|source|link)\b[^>]*?\b(?:href|src)=["']([^"']+)["']""", re.IGNORECASE)
URL_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
HTML_ANCHOR = re.compile(r"""<a\s[^>]*?(?:id|name)=["']([^"']+)["']""", re.IGNORECASE)


def strip_code(markdown_text, keep_inline_code=False):
    kept_lines = []
    fence_marker = None
    for line in markdown_text.split("\n"):
        fence_start = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence_marker:
            if fence_start and fence_start.group(1)[0] == fence_marker[0] and len(fence_start.group(1)) >= len(fence_marker):
                fence_marker = None
            kept_lines.append("")
            continue
        if fence_start:
            fence_marker = fence_start.group(1)
            kept_lines.append("")
            continue
        if keep_inline_code:
            kept_lines.append(line)
        else:
            kept_lines.append(re.sub(r"(`+)(?:(?!\1).)+\1", lambda found: " " * len(found.group(0)), line))
    return "\n".join(kept_lines)


def github_slug(heading_text):
    plain_text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading_text)
    plain_text = re.sub(r"(?<!\w)_+(.+?)_+(?!\w)", r"\1", plain_text)
    pieces = re.split(r"(`+[^`]*`+)", plain_text)
    plain_text = "".join(piece if piece.startswith("`") else re.sub(r"<[^>]+>", "", piece) for piece in pieces)
    plain_text = re.sub(r"[`*~]", "", plain_text)
    slug = plain_text.strip().lower()
    slug = re.sub(r"[^\w\- ]", "", slug)
    return slug.replace(" ", "-")


def anchors_of(markdown_text):
    found_anchors = set()
    seen_counts = {}
    for line in strip_code(markdown_text, keep_inline_code=True).split("\n"):
        heading = HEADING.match(line)
        if heading:
            slug = github_slug(heading.group(2))
            count = seen_counts.get(slug, 0)
            seen_counts[slug] = count + 1
            found_anchors.add(slug if count == 0 else f"{slug}-{count}")
    found_anchors.update(HTML_ANCHOR.findall(markdown_text))
    return found_anchors


def links_of(markdown_text):
    clean_text = strip_code(markdown_text)
    definitions = {name.lower(): target for name, target in REFERENCE_DEFINITION.findall(clean_text)}
    found_links = []
    for line_number, line in enumerate(clean_text.split("\n"), start=1):
        if REFERENCE_DEFINITION.match(line):
            target = REFERENCE_DEFINITION.match(line).group(2)
            found_links.append((line_number, target.strip("<>")))
            continue
        for match in INLINE_LINK.finditer(line):
            found_links.append((line_number, match.group(1).strip("<>")))
        for match in HTML_LINK.finditer(line):
            found_links.append((line_number, match.group(1).strip()))
        for match in REFERENCE_USE.finditer(line):
            name = match.group(1).lower()
            if match.group(1) and name not in definitions:
                found_links.append((line_number, f"[{match.group(1)}]"))
    return found_links



def suggest_path(missing_target, markdown_path, root_folder, all_files_by_name):
    wanted_name = Path(missing_target).name
    candidates = all_files_by_name.get(wanted_name, [])
    if len(candidates) != 1:
        return None
    relative = Path(os.path.relpath(candidates[0], markdown_path.parent))
    return relative.as_posix()


def check_file(markdown_path, root_folder, anchor_cache, all_files_by_name=None, skip_root_links=False):
    problems = []
    markdown_text = markdown_path.read_text(errors="replace")
    for line_number, target in links_of(markdown_text):
        if target.startswith("[") and target.endswith("]"):
            problems.append({"file": str(markdown_path), "line": line_number, "link": target, "problem": "reference has no definition"})
            continue
        if not target or URL_SCHEME.match(target) or target.startswith("//"):
            continue
        if skip_root_links and target.startswith("/"):
            continue
        path_part, _, fragment = target.partition("#")
        path_part = unquote(path_part.split("?", 1)[0])
        if path_part == "":
            target_file = markdown_path
        elif path_part.startswith("/"):
            target_file = root_folder / path_part.lstrip("/")
        else:
            target_file = markdown_path.parent / path_part
        if not target_file.exists():
            problem = {"file": str(markdown_path), "line": line_number, "link": target, "problem": "file not found"}
            suggestion = suggest_path(path_part, markdown_path, root_folder, all_files_by_name or {})
            if suggestion:
                problem["suggestion"] = suggestion
            problems.append(problem)
            continue
        if fragment and target_file.suffix.lower() in (".md", ".markdown"):
            if target_file not in anchor_cache:
                anchor_cache[target_file] = anchors_of(target_file.read_text(errors="replace"))
            if unquote(fragment).lower() not in {a.lower() for a in anchor_cache[target_file]}:
                problems.append({"file": str(markdown_path), "line": line_number, "link": target, "problem": "anchor not found"})
    return problems


def index_files_by_name(places):
    by_name = {}
    for place in places:
        place_path = Path(place)
        if place_path.is_dir():
            for candidate in place_path.rglob("*"):
                if candidate.is_file() and not SKIPPED_FOLDERS.intersection(candidate.relative_to(place_path).parts):
                    by_name.setdefault(candidate.name, []).append(candidate)
    return by_name


def find_markdown_files(places):
    found_files = []
    for place in places:
        place_path = Path(place)
        if place_path.is_file():
            found_files.append(place_path)
        elif place_path.is_dir():
            for candidate in sorted(place_path.rglob("*")):
                if candidate.suffix.lower() in (".md", ".markdown") and not SKIPPED_FOLDERS.intersection(candidate.relative_to(place_path).parts):
                    found_files.append(candidate)
    return found_files


def main(argv):
    wants_json = "--json" in argv
    skip_root_links = "--site-routes" in argv
    places = [arg for arg in argv[1:] if not arg.startswith("--")] or ["."]
    if any(not Path(place).exists() for place in places):
        print("usage: mdlinkcheck.py [folder or files...] [--json]", file=sys.stderr)
        return 2
    root_folder = Path(places[0]) if Path(places[0]).is_dir() else Path(places[0]).parent
    anchor_cache = {}
    all_problems = []
    files_by_name = index_files_by_name(places)
    for markdown_path in find_markdown_files(places):
        all_problems.extend(check_file(markdown_path, root_folder, anchor_cache, files_by_name, skip_root_links))
    if wants_json:
        print(json.dumps(all_problems, indent=2))
    else:
        for problem in all_problems:
            hint = f"  (did you mean {problem['suggestion']}?)" if problem.get("suggestion") else ""
            print(f"{problem['file']}:{problem['line']}: {problem['problem']}: {problem['link']}{hint}")
        if not all_problems:
            print("no broken links")
    return 1 if all_problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
