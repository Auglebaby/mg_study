"""Build a self-contained Pages artifact from an explicit public file list."""
import argparse
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import shutil
from urllib.parse import unquote, urlsplit

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
ARCH = ROOT / "frontend/junqin_web/arch"
PUBLIC = (
    "index.html", "styles.css", "app.js", "assets/campus.png", "assets/book.svg",
    "demo/index.html", "demo/demo.js", "demo/demo.css",
)
# Only republish screenshots that were individually reviewed, including their pixels.
SCREENS = {
    "01_welcome.png": "88a9e6d273ec9de0c19830efdce162159741bf61142cc1b33e8811e1db09f10e",
    "05_language_switch.png": "6581ba22425712408665e92a1222f3e2e2a2764118d55727c714ae24df925285",
}
UUID = r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b"
BLOCKED_RGB = (1007193, 1265226, 889992, 1138265, 1357990)
RULES = {
    "IP": r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])|(?:[0-9a-f]{1,4}:){5,}",
    "email": r"[\w.+-]+@[\w.-]+\.[a-z]{2,}",
    "phone/student ID": r"(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)|(?<![a-z0-9])\d{8,18}(?![a-z0-9])",
    "credentials": (
        r"""(?:password|passwd|secret|(?<!id-)token|api[_-]?key|密码)["']?\s*[:=]\s*["']?[\w./+-]{4,}"""
        r"|(?:sk-|app-|gh[pousr]_|github_pat_|Bearer\s+)[\w.-]{12,}"
        r"|-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|eyJ[\w-]+\.[\w-]+\."
    ),
    "instance ID": UUID,
    "palette": "|".join(f"#{rgb:06x}" for rgb in BLOCKED_RGB),
    "zoom": r"user-scalable\s*=\s*no",
}
# Pull names from the repository roster without embedding any in public sources.
roster = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
owners = re.findall(r"^\| \*\*(\w+)\*\* \| \x60([a-z]+)\x60", roster, re.M)
if len(owners) != 6:
    raise ValueError("Check the team roster before publishing")
ALIASES = {key: service for name, service in owners for key in (name, name[-2:])}
RULES["personal name"] = "|".join(map(re.escape, ALIASES))


def adapt_arch(name):
    source = (ARCH / name).read_text(encoding="utf-8")
    if name == "index.html":
        source = re.sub(
            r'<nav aria-label="站点入口">.*?</nav>',
            '<nav aria-label="站点入口"><a href="../">← 返回项目展示页</a>'
            '<a href="../demo/">交互 Demo</a></nav>', source, flags=re.S,
        ).replace("data:,", "../assets/book.svg")
        notice = (ROOT / "LICENSE").read_text(encoding="utf-8").splitlines()[0]
        source = source.replace("</body>", f"<footer><small>{notice}</small></footer>\n</body>")
    elif name == "app.js":
        # Keep topology, filtering and story actions. No console or live service links.
        source = "".join(
            line for line in source.splitlines(keepends=True)
            if not line.startswith("const local = ") and "difyOrigin" not in line and "打开入口" not in line
        )
        source = source.replace("item.href", "item.route").replace("负责人", "服务归属")
        if "location.hostname" in source or "target=" in source:
            raise ValueError("Upstream arch navigation changed")
    elif name == "data.js":
        for personal, service in ALIASES.items():
            source = source.replace(personal, service)
        source = re.sub(r"(app\('([a-z]+)', ')" + UUID, r"\g<1>\g<2>", source)
        source = source.replace("href:", "route:").replace("education_service_int", "education_service")
        source = source.replace("126 表", "136 表").replace("各表负责人", "共同维护")
    else:
        source = source.replace("opacity: .52", "opacity: 1").replace("#fffdf6", "#FCFBF6")
        source += """
.node a, #clear, #groups button { min-width: 44px }
.node.dim { border-style: dashed }
footer { margin-top: 32px; padding: 20px 0; color: var(--muted); border-top: 1px solid var(--line) }
.node .select { min-width: 0 }
.node .select:hover { color: var(--brick) }
.gateway .select:hover { color: var(--paper) }
button:disabled { opacity: 1; border-style: dashed }
@media (max-width: 380px) { .controls { flex-wrap: wrap } }
"""
    return source.replace("开发者", "业务服务")


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in {"src", "href", "poster", "action"}:
                self.urls.append(value)
            if key == "id":
                self.ids.add(value)


def verify(out):
    pages = {}
    links = []
    for path in out.rglob("*"):
        if path.suffix not in {".html", ".css", ".js", ".svg"}:
            continue
        source = path.read_text(encoding="utf-8")
        for label, rule in RULES.items():
            if re.search(rule, source, re.I):
                raise ValueError(f"{path.name}: blocked {label}")
        if path.suffix == ".html":
            page = References()
            page.feed(source)
            pages[path] = page.ids
            links.extend((path, url) for url in page.urls)
        elif path.suffix == ".css":
            links.extend((path, url) for url in re.findall(
                r"""(?:url\(\s*|@import\s+)['"]?([^)'"\s]+)""", source))
        elif path.suffix == ".js":
            links.extend((path, url) for url in re.findall(r"""from ['"]([^'"]+)['"]""", source))
    for path, url in links:
        parsed = urlsplit(url)
        location = unquote(parsed.path)
        if not url or parsed.scheme or parsed.netloc or location.startswith("/") or "\\" in location:
            raise ValueError(f"{path.name}: expected a relative URL")
        target = (path.parent / location).resolve() if location else path
        if target.is_dir():
            target /= "index.html"
        if not target.is_relative_to(out) or not target.is_file():
            raise ValueError(f"{path.name}: broken link {url}")
        anchor = parsed.fragment
        if target == out / "arch/index.html" and anchor in {"dify", "chains", "topology"}:
            continue
        if anchor and anchor not in pages.get(target, set()):
            raise ValueError(f"{path.name}: missing anchor {anchor}")
    print(f"Checked {len(links)} references, {len(pages)} pages and {len(SCREENS)} reviewed screenshots.")


def build(destination):
    out = destination.resolve()
    # Never recursively delete a source tree or an unrelated non-empty directory.
    if ROOT.is_relative_to(out) or out.is_relative_to(SITE) or destination.is_symlink():
        raise ValueError("Unsafe output path")
    if out.is_relative_to(ROOT) and out.parts[len(ROOT.parts)].lower() in {
        ".git", ".github", "backend", "frontend", "dify", "docs", "sql"
    }:
        raise ValueError("Protected repository path")
    markers = (".nojekyll", "demo/demo.js", "index.html")
    if out.exists() and any(out.iterdir()) and not all((out / p).is_file() for p in markers):
        raise ValueError("Choose an empty directory or an existing Mg Study build")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        staged = Path(temp) / "site"
        populate(staged)
        verify(staged)
        if out.exists():
            shutil.rmtree(out)
        staged.rename(out)


def populate(out):
    (out / "arch").mkdir(parents=True)
    (out / "assets/screenshots").mkdir(parents=True)
    (out / "demo").mkdir()
    for name in PUBLIC:
        shutil.copyfile(SITE / name, out / name)
    for name in ("index.html", "styles.css", "app.js", "data.js"):
        (out / "arch" / name).write_text(adapt_arch(name), encoding="utf-8")
    for name, digest in SCREENS.items():
        data = (ROOT / "docs/junqin/prototypes" / name).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Re-review changed screenshot: {name}")
        (out / "assets/screenshots" / name).write_bytes(data)
    (out / ".nojekyll").touch()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "_site")
    build(parser.parse_args().out)
