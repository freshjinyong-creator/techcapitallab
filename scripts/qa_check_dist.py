#!/usr/bin/env python3
"""Post-build QA gate for TechCapitalLab dist/ output.

Uses Python standard library only (no external bs4 dependency) so it runs in
Cloudflare Pages build environments out of the box.

Checks built HTML pages under dist/ and exits 1 if any check fails:
  1. <del> tags anywhere in rendered body (blocks GFM single-~ strikethrough bug)
  2. Exposed '**' markdown asterisks in <main> visible text (excluding code/pre/script/style)
  3. Banned legacy branding phrases in visible text, meta description, and JSON-LD
     - Global list across all checked pages
     - /category/ list across /category/ and /category/** pages
  4. Missing local <img src="/..."> assets under dist/
  5. Duplicate <img> filename stems within the same post HTML
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from collections import defaultdict
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

REPO_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = REPO_ROOT / "dist"
POSTS_DIR = REPO_ROOT / "src" / "content" / "posts"

GLOBAL_BANNED_PHRASES = [
    "수석 분석가",
    "전문 금융·경제 매거진",
    "증권사 리서치 자료를 바탕으로",
    "데이터와 리포트를 바탕으로 금융 및 투자 가치를 재해석하는",
]

CATEGORY_BANNED_PHRASES = [
    "증권사 리포트",
    "실전 차트",
    "수석 분석가",
    "1. 경제 기초",
    "2. 뉴스 속 경제",
    "3. 증권사",
    "4. 실전 차트",
    "Report Lab",
    "Chart Analysis",
    "Economy Basics",
    "News & Macro",
]

IGNORED_TEXT_TAGS = {"script", "style", "pre", "code", "noscript", "svg", "template"}
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class PageInspector(HTMLParser):
    """Lightweight stdlib HTML parser extracting exactly what the QA gate checks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.has_body = False
        self.has_main = False

        self.body_text_parts: list[str] = []
        self.main_text_parts: list[str] = []
        self.meta_parts: list[str] = []
        self.ld_parts: list[str] = []
        self._in_ld_json = False
        self._ld_buf: list[str] = []

        self.dels_body: list[str] = []
        self.dels_all: list[str] = []
        self._del_depth_stack: list[list[str]] = []

        self.body_imgs: list[str] = []
        self.main_imgs: list[str] = []

    def _in_tag(self, tag: str) -> bool:
        return tag in self.stack

    def _in_ignored(self) -> bool:
        return any(t in IGNORED_TEXT_TAGS for t in self.stack)

    def _in_code_or_pre(self) -> bool:
        return "pre" in self.stack or "code" in self.stack

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if t == "body":
            self.has_body = True
        elif t == "main":
            self.has_main = True
        elif t == "meta":
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            if name == "description" or prop in {"og:description", "twitter:description"}:
                content = attr_map.get("content", "")
                if content:
                    self.meta_parts.append(content)
        elif t == "script":
            if attr_map.get("type", "").lower() == "application/ld+json":
                self._in_ld_json = True
                self._ld_buf = []
        elif t == "del" and not self._in_code_or_pre():
            self._del_depth_stack.append([])
        elif t == "img":
            src = attr_map.get("src", "").strip()
            if src:
                if self._in_tag("body") or not self.has_body:
                    self.body_imgs.append(src)
                if self._in_tag("main"):
                    self.main_imgs.append(src)

        if t not in VOID_TAGS:
            self.stack.append(t)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script" and self._in_ld_json:
            text = "".join(self._ld_buf).strip()
            if text:
                self.ld_parts.append(text)
            self._in_ld_json = False
            self._ld_buf = []
        elif t == "del" and self._del_depth_stack:
            del_text = " ".join("".join(self._del_depth_stack.pop()).split())
            self.dels_all.append(del_text)
            if self._in_tag("body") or not self.has_body:
                self.dels_body.append(del_text)

        # Pop stack down to matching tag (handles slightly malformed HTML gracefully)
        if t in self.stack:
            while self.stack:
                popped = self.stack.pop()
                if popped == t:
                    break

    def handle_data(self, data: str) -> None:
        if self._in_ld_json:
            self._ld_buf.append(data)
            return
        if self._del_depth_stack:
            self._del_depth_stack[-1].append(data)
        if self._in_ignored():
            return
        if not data:
            return
        if self._in_tag("body") or not self.has_body:
            self.body_text_parts.append(data)
        if self._in_tag("main"):
            self.main_text_parts.append(data)

    def body_text(self) -> str:
        return " ".join(" ".join(self.body_text_parts).split())

    def main_text(self) -> str:
        return " ".join(" ".join(self.main_text_parts).split()) if self.has_main else self.body_text()

    def dels(self) -> list[str]:
        return self.dels_body if self.has_body else self.dels_all

    def imgs(self) -> list[str]:
        return self.main_imgs if self.has_main else self.body_imgs


def load_post_flags() -> dict[str, dict[str, bool]]:
    flags: dict[str, dict[str, bool]] = {}
    if not POSTS_DIR.is_dir():
        return flags
    for path in sorted(POSTS_DIR.iterdir()):
        if path.suffix not in {".md", ".mdx"}:
            continue
        raw = path.read_text(encoding="utf-8")
        m = re.match(r"^---\r?\n(.*?)\r?\n---", raw, re.S)
        fm = m.group(1) if m else ""
        draft = bool(re.search(r"^\s*draft\s*:\s*true\s*$", fm, re.M))
        noindex = bool(re.search(r"^\s*noindex\s*:\s*true\s*$", fm, re.M))
        flags[path.stem] = {"draft": draft, "noindex": noindex}
    return flags


def collect_target_htmls() -> list[Path]:
    targets: set[Path] = set()
    if (DIST_DIR / "index.html").is_file():
        targets.add(DIST_DIR / "index.html")
    for child in sorted(DIST_DIR.iterdir()):
        if child.is_dir() and child.name not in {"_astro", "pagefind", "images", "data"}:
            idx = child / "index.html"
            if idx.is_file():
                targets.add(idx)
    category_dir = DIST_DIR / "category"
    if category_dir.is_dir():
        for html in sorted(category_dir.rglob("index.html")):
            targets.add(html)
    posts_dir = DIST_DIR / "posts"
    if posts_dir.is_dir():
        for child in sorted(posts_dir.iterdir()):
            if child.is_dir() and not child.name.isdigit():
                idx = child / "index.html"
                if idx.is_file():
                    targets.add(idx)
    return sorted(targets)


def snippet(text: str, needle: str, radius: int = 30) -> str:
    idx = text.find(needle)
    if idx < 0:
        return ""
    start = max(0, idx - radius)
    end = min(len(text), idx + len(needle) + radius)
    return text[start:end].replace("\n", " ").strip()


def inspect_page(html_path: Path) -> PageInspector:
    raw = html_path.read_text(encoding="utf-8", errors="replace")
    parser = PageInspector()
    parser.feed(raw)
    parser.close()
    return parser


def image_stem(src: str) -> str:
    """Return normalized image filename stem, stripping Astro hashes under /_astro/."""
    if not src or src.lower().startswith("data:"):
        return ""
    path = unquote(urlsplit(src).path)
    name = PurePosixPath(path).name
    if not name:
        return ""
    stem = PurePosixPath(name).stem
    if path.startswith("/_astro/"):
        stem = re.sub(r"\.[A-Za-z0-9_-]{6,}$", "", stem)
    return stem.lower()


def find_duplicate_image_stems(imgs: list[str]) -> dict[str, list[str]]:
    """Return mapping of normalized image stem -> srcs when a stem appears >= 2 times."""
    by_stem: dict[str, list[str]] = defaultdict(list)
    for src in imgs:
        stem = image_stem(src)
        if stem:
            by_stem[stem].append(src)
    return {stem: srcs for stem, srcs in sorted(by_stem.items()) if len(srcs) >= 2}


def check_page(html_path: Path, inspector: PageInspector) -> list[str]:
    rel = html_path.relative_to(DIST_DIR).as_posix()
    is_category = rel == "category/index.html" or rel.startswith("category/")
    is_post = bool(re.match(r"^posts/([^/]+)/index\.html$", rel))
    failures: list[str] = []

    # 1. <del> tag check (exclude code/pre)
    dels = inspector.dels()
    if dels:
        sample = "; ".join(repr(s[:40]) for s in dels[:3])
        failures.append(f"<del> 태그 {len(dels)}건 ({sample})")

    # 2. Exposed '**' in <main> visible text
    main_text = inspector.main_text()
    if "**" in main_text:
        count = main_text.count("**")
        failures.append(f"<main> 노출 '**' {count}건 ({snippet(main_text, '**')!r})")

    # 3. Legacy branding phrase check (visible body + meta description + JSON-LD)
    haystack = "\n".join([inspector.body_text(), *inspector.meta_parts, *inspector.ld_parts])
    banned = list(GLOBAL_BANNED_PHRASES)
    if is_category:
        for p in CATEGORY_BANNED_PHRASES:
            if p not in banned:
                banned.append(p)
    for phrase in banned:
        if phrase in haystack:
            failures.append(f"금지 옛 문구 잔존: {phrase!r}")

    # 4. Local <img src="/..."> asset existence check
    missing_imgs: list[str] = []
    for src in inspector.imgs():
        if not src.startswith("/") or src.startswith("//"):
            continue
        clean_path = unquote(urlsplit(src).path).lstrip("/")
        if not clean_path:
            continue
        target = (DIST_DIR / clean_path).resolve()
        try:
            target.relative_to(DIST_DIR.resolve())
        except ValueError:
            missing_imgs.append(src)
            continue
        if not target.is_file():
            missing_imgs.append(src)
    if missing_imgs:
        unique_missing = sorted(set(missing_imgs))
        failures.append(f"누락된 로컬 이미지 {len(unique_missing)}건: {', '.join(unique_missing)}")

    # 5. Duplicate <img> filename stem check within the same post HTML
    if is_post:
        dup_stems = find_duplicate_image_stems(inspector.imgs())
        if dup_stems:
            details = "; ".join(
                f"{stem} x{len(srcs)} ({', '.join(srcs)})"
                for stem, srcs in dup_stems.items()
            )
            failures.append(f"중복 이미지 stem {len(dup_stems)}건: {details}")

    return failures


def main() -> int:
    if not DIST_DIR.is_dir():
        print(f"[QA FAIL] dist/ 디렉토리가 없습니다: {DIST_DIR}", file=sys.stderr)
        return 1

    post_flags = load_post_flags()
    targets = collect_target_htmls()
    if not targets:
        print(f"[QA FAIL] 검사할 HTML 파일이 없습니다: {DIST_DIR}", file=sys.stderr)
        return 1

    failed_pages: list[tuple[str, list[str]]] = []
    post_scan_rows: list[tuple[str, str, int, int, int]] = []

    for html_path in targets:
        rel = html_path.relative_to(DIST_DIR).as_posix()
        inspector = inspect_page(html_path)
        issues = check_page(html_path, inspector)
        if issues:
            failed_pages.append((rel, issues))

        m = re.match(r"^posts/([^/]+)/index\.html$", rel)
        if m:
            slug = m.group(1)
            flags = post_flags.get(slug, {"draft": False, "noindex": False})
            kind = "NOINDEX" if flags["noindex"] else "INDEX"
            del_cnt = len(inspector.dels())
            star_cnt = inspector.main_text().count("**")
            dup_img_cnt = len(find_duplicate_image_stems(inspector.imgs()))
            post_scan_rows.append((slug, kind, del_cnt, star_cnt, dup_img_cnt))

    passed_count = len(targets) - len(failed_pages)
    print(f"=== dist QA 게이트 결과: 총 {len(targets)}페이지 | 통과 {passed_count} | 실패 {len(failed_pages)} ===")

    if post_scan_rows:
        idx_rows = [r for r in post_scan_rows if r[1] == "INDEX"]
        ni_rows = [r for r in post_scan_rows if r[1] == "NOINDEX"]
        print(f"\n[포스트 <del> / '**' / 중복 이미지 전수 스캔] 색인 대상 {len(idx_rows)}건 / noindex {len(ni_rows)}건 (총 {len(post_scan_rows)}건)")
        for slug, kind, del_cnt, star_cnt, dup_img_cnt in sorted(post_scan_rows, key=lambda x: (x[1] != "INDEX", x[0])):
            mark = "FAIL" if (del_cnt or star_cnt or dup_img_cnt) else "OK"
            print(f"  - [{kind:7s}] [{mark:4s}] del={del_cnt} star={star_cnt} dup_img={dup_img_cnt}  {slug}")

    if failed_pages:
        print("\n[실패 목록]")
        for rel, issues in failed_pages:
            print(f"  ✗ {rel}")
            for issue in issues:
                print(f"      - {issue}")
        return 1

    print("\n[통과] 모든 페이지가 QA 게이트를 통과했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
