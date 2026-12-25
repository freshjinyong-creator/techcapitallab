#!/usr/bin/env python3
"""Post-build QA gate for TechCapitalLab dist/ output.

Checks built HTML pages under dist/ and exits 1 if any check fails:
  1. <del> tags anywhere in rendered body (blocks GFM single-~ strikethrough bug)
  2. Exposed '**' markdown asterisks in <main> visible text (excluding code/pre/script/style)
  3. Banned legacy branding phrases in visible text, meta description, and JSON-LD
     - Global list across all checked pages
     - /category/ list across /category/ and /category/** pages
  4. Missing local <img src="/..."> assets under dist/
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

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
    # Top-level single pages (about, contact, privacy, search, chart, archives, etc.)
    for child in sorted(DIST_DIR.iterdir()):
        if child.is_dir() and child.name not in {"_astro", "pagefind", "images", "data"}:
            idx = child / "index.html"
            if idx.is_file():
                targets.add(idx)
    # All category pages
    category_dir = DIST_DIR / "category"
    if category_dir.is_dir():
        for html in sorted(category_dir.rglob("index.html")):
            targets.add(html)
    # All post detail pages (excluding numeric pagination like /posts/2/)
    posts_dir = DIST_DIR / "posts"
    if posts_dir.is_dir():
        for child in sorted(posts_dir.iterdir()):
            if child.is_dir() and not child.name.isdigit():
                idx = child / "index.html"
                if idx.is_file():
                    targets.add(idx)
    return sorted(targets)


def extract_visible_text(node) -> str:
    clone = BeautifulSoup(str(node), "html.parser")
    for tag in clone.find_all(IGNORED_TEXT_TAGS):
        tag.decompose()
    return clone.get_text(" ", strip=True)


def snippet(text: str, needle: str, radius: int = 30) -> str:
    idx = text.find(needle)
    if idx < 0:
        return ""
    start = max(0, idx - radius)
    end = min(len(text), idx + len(needle) + radius)
    return text[start:end].replace("\n", " ").strip()


def check_page(html_path: Path) -> list[str]:
    rel = html_path.relative_to(DIST_DIR).as_posix()
    is_category = rel == "category/index.html" or rel.startswith("category/")
    raw = html_path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(raw, "html.parser")

    failures: list[str] = []

    body = soup.body or soup
    main = soup.find("main") or body

    # 1. <del> tag check (exclude code/pre)
    dels = []
    for d in body.find_all("del"):
        if d.find_parent(["pre", "code"]):
            continue
        dels.append(d.get_text(" ", strip=True))
    if dels:
        sample = "; ".join(repr(s[:40]) for s in dels[:3])
        failures.append(f"<del> 태그 {len(dels)}건 ({sample})")

    # 2. Exposed '**' in <main> visible text
    main_text = extract_visible_text(main)
    if "**" in main_text:
        count = main_text.count("**")
        failures.append(f"<main> 노출 '**' {count}건 ({snippet(main_text, '**')!r})")

    # 3. Legacy branding phrase check (visible body + meta description + JSON-LD)
    meta_parts: list[str] = []
    for meta in soup.find_all("meta"):
        name = (meta.get("name") or "").lower()
        prop = (meta.get("property") or "").lower()
        if name == "description" or prop in {"og:description", "twitter:description"}:
            if meta.get("content"):
                meta_parts.append(str(meta["content"]))
    for ld in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if ld.string:
            meta_parts.append(ld.string)
    body_text = extract_visible_text(body)
    haystack = "\n".join([body_text, *meta_parts])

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
    for img in main.find_all("img"):
        src = (img.get("src") or "").strip()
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
    post_scan_rows: list[tuple[str, str, int, int]] = []  # (slug, kind, del_cnt, star_cnt)

    for html_path in targets:
        rel = html_path.relative_to(DIST_DIR).as_posix()
        issues = check_page(html_path)
        if issues:
            failed_pages.append((rel, issues))

        # Collect per-post <del> / '**' metrics for transparent reporting
        m = re.match(r"^posts/([^/]+)/index\.html$", rel)
        if m:
            slug = m.group(1)
            flags = post_flags.get(slug, {"draft": False, "noindex": False})
            kind = "NOINDEX" if flags["noindex"] else "INDEX"
            raw = html_path.read_text(encoding="utf-8", errors="replace")
            soup = BeautifulSoup(raw, "html.parser")
            body = soup.body or soup
            main = soup.find("main") or body
            del_cnt = sum(1 for d in body.find_all("del") if not d.find_parent(["pre", "code"]))
            star_cnt = extract_visible_text(main).count("**")
            post_scan_rows.append((slug, kind, del_cnt, star_cnt))

    passed_count = len(targets) - len(failed_pages)
    print(f"=== dist QA 게이트 결과: 총 {len(targets)}페이지 | 통과 {passed_count} | 실패 {len(failed_pages)} ===")

    if post_scan_rows:
        idx_rows = [r for r in post_scan_rows if r[1] == "INDEX"]
        ni_rows = [r for r in post_scan_rows if r[1] == "NOINDEX"]
        print(f"\n[포스트 <del> / '**' 전수 스캔] 색인 대상 {len(idx_rows)}건 / noindex {len(ni_rows)}건 (총 {len(post_scan_rows)}건)")
        for slug, kind, del_cnt, star_cnt in sorted(post_scan_rows, key=lambda x: (x[1] != "INDEX", x[0])):
            mark = "FAIL" if (del_cnt or star_cnt) else "OK"
            print(f"  - [{kind:7s}] [{mark:4s}] del={del_cnt} star={star_cnt}  {slug}")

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
