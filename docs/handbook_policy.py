"""Validate generated handbook pages and restrict executable content on static hosting."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

# Reviewed inline theme initialization and search focus code for the pinned theme.
THEME = {"P1Gd/Wqjqq8uduID7MOciZi3jIWvAuyCldpRMjsiEjw=",
         "mNyD6WQ4vKGmtbf2Mk6RMjMo7k6Ib4wzc6b1fvYgVHE="}
SCRIPTS = {"_static/" + s + ".js" for s in (
    "scripts/fontawesome", "scripts/bootstrap", "scripts/pydata-sphinx-theme",
    "documentation_options", "doctools", "sphinx_highlight", "translations",
    "searchtools", "language_data")} | {"searchindex.js"}
RELEASE = "https://github.com/wangtianxiang/EndoResearch/releases/tag/"
EXECUTABLE = re.compile(r"\.(exe|msi|msix|scr|bat|cmd|ps1|vbs|com\.exe|dll)(?:$|[/?#])", re.I)
META = '<meta http-equiv="Content-Security-Policy" content="'


def digest(text):
    return b64encode(sha256(text.encode()).digest()).decode()


class Page(HTMLParser):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.hashes = set()
        self.releases = []
        self.inline = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if any(k.startswith("on") for k in a) or tag in {"iframe", "object", "embed", "base", "frame"}:
            raise ValueError(f"Unexpected active content in {self.name}")
        if tag == "meta" and (a.get("http-equiv") or "").strip().lower() == "refresh":
            raise ValueError("Automatic redirect")
        if tag == "form" and (a.get("action") not in ("search.html", "#") or
                              (a.get("method") or "").lower() != "get"):
            raise ValueError("Unexpected form")
        if tag == "input" and a.get("type") != "search" or tag in {"textarea", "select"} or "formaction" in a:
            raise ValueError("Unexpected input")
        for key in ("href", "src", "poster", "download"):
            raw = (a.get(key) or "").strip()
            value = unquote(raw).replace("\\", "/")
            url = urlsplit(value)
            if (value.startswith("//") or url.scheme not in ("", "https") or
                    url.netloc and (tag != "a" or key != "href") or
                    EXECUTABLE.search(value) or "/releases/download/" in value.lower()):
                raise ValueError(f"Unsafe {key} in {self.name}")
            if "/releases/tag/" in value:
                if self.name != "start.html" or not re.fullmatch(re.escape(RELEASE) + r"v[0-9][\w.-]*", raw):
                    raise ValueError("Unexpected release link")
                self.releases.append(raw)
        if tag == "script":
            if "src" in a:
                if urlsplit(a["src"]).path not in SCRIPTS:
                    raise ValueError("Unexpected script")
            else:
                self.inline = ""

    def handle_data(self, data):
        if self.inline is not None:
            self.inline += data

    def handle_endtag(self, tag):
        if tag == "script" and self.inline is not None:
            key = digest(self.inline)
            if key not in THEME and self.inline != f"DOCUMENTATION_OPTIONS.pagename = '{self.name[:-5]}';":
                raise ValueError(f"Unreviewed inline script in {self.name}")
            self.hashes.add(key)
            self.inline = None


def protect(path):
    html = path.read_text(encoding="utf8")
    page = Page(path.name)
    page.feed(html)
    page.close()
    if path.name == "start.html" and len(page.releases) != 1:
        raise ValueError("Expected one release page on the installation page")
    hashes = " ".join(f"'sha256-{key}'" for key in sorted(page.hashes))
    policy = (f"default-src 'none'; script-src 'self' {hashes}; style-src 'self' 'unsafe-inline'; "
              "img-src 'self' data:; font-src 'self'; media-src 'self'; connect-src 'self'; "
              "form-action 'self'; base-uri 'none'; object-src 'none'")
    if html.count("<head>") != 1:
        raise ValueError(f"Missing document head in {path.name}")
    html = re.sub(re.escape(META) + r'[^"]*">\n?', '', html)
    path.write_text(html.replace("<head>", '<head>' + META + policy + '">\n'), encoding="utf8")


def secure_site(app, exception):
    if exception or app.builder.name != "html":
        return
    root = Path(app.outdir)
    # Chinese has one plural form. Keep translations without Sphinx's dynamic JS compiler.
    script = root / "_static/doctools.js"
    code = script.read_text(encoding="utf8")
    plural = """new Function(
      "n",
      `return (${catalog.plural_expr})`
    )"""
    if '"plural_expr": "0"' not in (root / "_static/translations.js").read_text(encoding="utf8"):
        raise ValueError("Review Sphinx plural handling for this locale")
    if plural in code:
        script.write_text(code.replace(plural, "() => 0"), encoding="utf8")
    elif "Documentation.PLURAL_EXPR = () => 0;" not in code:
        raise ValueError("Review updated Sphinx translation code")
    # This is a Jinja build input copied by the theme, not a published document.
    (root / "_static/webpack-macros.html").unlink(missing_ok=True)
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if EXECUTABLE.search(path.name):
            raise ValueError("Executable in handbook output")
        if path.suffix.lower() == ".html" and path.name != "googleead242134e7cedf3.html":
            protect(path)


def setup(app):
    app.connect("build-finished", secure_site)
