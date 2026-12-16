"""Norvak QA v1.1: offline, configurable checks for static websites."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".github"}
META_IMAGES = {"og:image", "og:image:url", "og:image:secure_url",
               "twitter:image", "twitter:image:src"}
CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)]*))\s*\)""", re.I)
CSS_IMPORT = re.compile(r"""@import\s+(?:"([^"]+)"|'([^']+)')""", re.I)
JS_SUFFIXES = {".js", ".mjs", ".cjs"}


def srcset_urls(value):
    """Collect URL tokens; do not split commas inside data URLs."""
    pos = 0
    while pos < len(value):
        while pos < len(value) and (value[pos].isspace() or value[pos] == ","):
            pos += 1
        start = pos
        while pos < len(value) and not value[pos].isspace():
            pos += 1
        token = value[start:pos]
        if not token:
            break
        yield token.rstrip(",")
        if token.endswith(","):
            continue
        depth = 0
        while pos < len(value):
            ch = value[pos]
            pos += 1
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                break


class Page(HTMLParser):
    def __init__(self, path, errors):
        super().__init__(convert_charrefs=True)
        self.path, self.errors = path, errors
        self.ids, self.anchors, self.refs = set(), set(), []
        self.context = []
        self.canonicals, self.metadata = [], {}
        self.brand = {"h1": [], "footer": []}
        self.text = {"h1": "", "footer": ""}
        self.capture = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        line = self.getpos()[0]
        if tag in ("h1", "footer"):
            self.context.append(tag)
        if a.get("id"):
            value = a["id"]
            if value in self.ids:
                self.errors.append(f"{self.path}:{line}: duplicate id {value}")
            self.ids.add(value)
            self.anchors.add(value)
        if tag == "a" and a.get("name"):
            self.anchors.add(a["name"])
        for key in ("href", "src", "poster"):
            if a.get(key):
                self.refs.append((line, a[key]))
        for key in ("srcset", "imagesrcset"):
            if a.get(key):
                self.refs.extend((line, url) for url in srcset_urls(a[key]))
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonicals.append(a.get("href"))
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key:
                self.metadata.setdefault(key, []).append(a.get("content"))
        if tag == "meta" and (a.get("property") or a.get("name") or "").lower() in META_IMAGES:
            if a.get("content"):
                self.refs.append((line, a["content"]))
        if tag == "span":
            record = None
            if self.context and "data-en" in a and "data-es" in a:
                record = [a["data-en"], a["data-es"], ""]
                self.brand[self.context[-1]].append(record)
            self.capture.append(record)
        if a.get("style"):
            self.refs.extend((line, next(x for x in m.groups() if x is not None))
                             for m in CSS_URL.finditer(a["style"]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "span" and self.capture:
            self.capture.pop()
        if tag in self.context:
            self.context.remove(tag)

    def handle_data(self, data):
        if self.context:
            self.text[self.context[-1]] += data
        for item in self.capture:
            if item is not None:
                item[2] += data


def project_files(root):
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            yield Path(directory) / name


def audit(root, config, check_js=True):
    root = root.resolve()
    errors, documents, external = [], {}, set()
    local_count = 0
    files = list(project_files(root))
    host = config["site_host"].lower()
    prefix = config["site_prefix"]
    if not prefix.startswith("/") or not prefix.endswith("/"):
        raise ValueError("site_prefix must start and end with /")
    banned = [urlsplit(u) for u in config.get("forbidden_links", [])]

    def rel(path):
        return path.relative_to(root).as_posix()

    # Explicit project settings: templates are included in root-level HTML pages;
    # declared SPA fragments belong to a specific entry page, not all pages.
    template_roots = config.get("template_roots", {})
    dynamic_routes = config.get("dynamic_routes", {})
    for template, directory in template_roots.items():
        if not (root / template).is_file():
            errors.append(f"Configured template missing: {template}")
        resolved = (root / directory).resolve()
        if not resolved.is_relative_to(root) or not resolved.is_dir():
            errors.append(f"Invalid template root: {template} -> {directory}")
    for entry, routes in dynamic_routes.items():
        if not (root / entry).is_file() or not isinstance(routes, list) or not all(
                isinstance(route, str) and route and not route.startswith("#") for route in routes):
            errors.append(f"Invalid dynamic route configuration: {entry}")

    def check(source, line, raw):
        nonlocal local_count
        raw = raw.strip()
        if not raw:
            return
        try:
            u = urlsplit(raw)
        except ValueError:
            errors.append(f"{rel(source)}:{line}: invalid URL {raw}")
            return
        if u.scheme and u.scheme.lower() not in ("http", "https"):
            return
        for old in banned:
            if u.hostname and u.hostname.lower() == old.hostname.lower() and (
                    u.path.rstrip("/") == old.path.rstrip("/") or
                    u.path.startswith(old.path.rstrip("/") + "/")):
                errors.append(f"{rel(source)}:{line}: deprecated Norvak link {raw}")
        if u.netloc:
            if (u.hostname or "").lower() != host or not u.path.startswith(prefix):
                external.add(raw)
                return
            target = root / unquote(u.path[len(prefix):])
        elif u.path.startswith(prefix):
            target = root / unquote(u.path[len(prefix):])
        elif u.path.startswith("/"):
            errors.append(f"{rel(source)}:{line}: root-relative URL outside project {raw}")
            return
        elif u.path:
            context = root / template_roots[rel(source)] if rel(source) in template_roots else source.parent
            target = context / unquote(u.path)
        else:
            target = source
        local_count += 1
        target = target.resolve()
        if target.is_dir():
            target = target / "index.html"
        if not target.is_relative_to(root) or not target.is_file():
            errors.append(f"{rel(source)}:{line}: missing resource {raw}")
        elif u.fragment and target in documents:
            fragment = unquote(u.fragment)
            if fragment not in documents[target].anchors and fragment not in dynamic_routes.get(rel(target), []):
                errors.append(f"{rel(source)}:{line}: missing anchor {raw}")

    for path in files:
        if path.suffix.lower() == ".html":
            page = Page(rel(path), errors)
            page.feed(path.read_text(encoding="utf-8"))
            page.close()
            documents[path.resolve()] = page
    if not documents:
        errors.append("No HTML pages found")
    for required in config.get("required_pages", []):
        if (root / required).resolve() not in documents:
            errors.append(f"Missing required page {required}")
    for path, page in documents.items():
        for line, raw in page.refs:
            check(path, line, raw)
    for path in files:
        if path.suffix.lower() == ".css":
            css = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
            for regex in (CSS_URL, CSS_IMPORT):
                for m in regex.finditer(css):
                    check(path, css.count("\n", 0, m.start()) + 1,
                          next(x for x in m.groups() if x is not None))
    for name, rules in config.get("branding", {}).items():
        page = documents.get((root / name).resolve())
        if page is None:
            errors.append(f"{name}: branding page missing")
            continue
        for scope, expected in rules.items():
            if scope == "signature":
                if expected not in page.text["h1"]:
                    errors.append(f"{name}: missing cultural signature")
                continue
            # The footer also contains unrelated bilingual copy (location, etc.).
            # Match slogan elements by either approved language; missing or wrong
            # pairs still fail, without treating other footer copy as a slogan.
            en = {r[0] for r in expected}
            es = {r[1] for r in expected}
            actual = [r for r in page.brand[scope] if r[0] in en or r[1] in es]
            pairs = [[r[0], r[1]] for r in actual]
            if pairs != expected or any(r[2].strip() != r[0] for r in actual):
                errors.append(f"{name}: incorrect bilingual slogan or English fallback in {scope}")
    seo = config.get("seo")
    if seo:
        expected_pages = seo["canonical_pages"]
        for name, expected_url in expected_pages.items():
            page = documents.get((root / name).resolve())
            if page is None:
                errors.append(f"{name}: SEO page missing")
                continue
            if page.canonicals != [expected_url]:
                errors.append(f"{name}: incorrect canonical URL")
            for key, expected in {
                "og:url": expected_url,
                "og:image": seo["social_image"],
                "twitter:image": seo["social_image"],
                "twitter:card": "summary_large_image",
            }.items():
                if page.metadata.get(key) != [expected]:
                    errors.append(f"{name}: incorrect {key}")
        try:
            ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            sitemap = ElementTree.parse(root / "sitemap.xml")
            actual = [node.text for node in sitemap.findall("s:url/s:loc", ns)]
            if sorted(actual, key=str) != sorted(expected_pages.values()):
                errors.append("sitemap.xml: incorrect canonical page URLs")
        except (OSError, ElementTree.ParseError):
            errors.append("sitemap.xml: missing or invalid")
        try:
            expected_sitemap = f"https://{host}{prefix}sitemap.xml"
            lines = (root / "robots.txt").read_text(encoding="utf-8").splitlines()
            actual = [line.split(":", 1)[1].strip() for line in lines
                      if line.lower().startswith("sitemap:")]
            if actual != [expected_sitemap]:
                errors.append("robots.txt: incorrect sitemap URL")
        except OSError:
            errors.append("robots.txt: missing")
    js_files = [p for p in files if p.suffix.lower() in JS_SUFFIXES]
    if check_js:
        for path in js_files:
            result = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
            if result.returncode:
                errors.append(f"{rel(path)}: JavaScript syntax error\n{result.stderr.strip()}")
    return {"pages": len(documents), "local_references": local_count,
            "external_unchecked": len(external), "javascript_files": len(js_files), "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--config", type=Path, default=Path("tools/norvak-qa.json"))
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    result = audit(args.root, config)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
