#!/usr/bin/env python3
"""Build the website into ../web/ (next to ios/ in the kalimat repo) from site-src/ and the app's puzzle packs.

    python3 tools/build_site.py [--base-url https://example.com/kalimat]

- site-src/pages/*.html: page bodies. The first lines are meta comments:
      <!--title: ...-->  <!--description: ...-->  <!--heading: ...-->  <!--hero: big|small-->
  Everything after them is the page's <main> content.
- app/Resources/Packs/*.json: one answers page per puzzle (answers/p01-001.html),
  one page per pack (answers/p01.html) and a hub (answers/index.html).
- Word search: the app's own Swift generator is compiled and run (tools/export_wordsearch.swift)
  so the grids match the game exactly: answers/p01-w001.html, answers/ws-p01.html.
- site-src/static/: copied as-is (stylesheet, icons, self-hosted font).

Every page gets the same <head> (title, description, Open Graph, icons) and footer.
With --base-url, pages also get a canonical link and a sitemap.xml is written.
Standard library only.
"""
import argparse, collections, datetime, glob, html, json, os, re, shutil, subprocess, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "site-src")
OUT = os.path.join(os.path.dirname(ROOT), "web")   # sibling folder in the kalimat repo: web/
# Files in web/ that the build does not produce and must keep.
KEEP = {".git", ".gitignore", "README.md", "vercel.json"}
PACKS = os.path.join(ROOT, "app", "Resources", "Packs")
WS_CACHE = os.path.join(SRC, "wordsearch.json")   # last export, used when swiftc is unavailable

APP = "كلمات"
APP_EN = "Kalimat"
PUBLISHER = "Zakaria Makhkhas"
EMAIL = "makhkhas.zakaria@gmail.com"
APP_STORE_ID = "6835100780"
STORE_URL = f"https://apps.apple.com/app/id{APP_STORE_ID}"

CATEGORIES = {"gulf": "الخليج", "geography": "جغرافيا", "religion": "ديني", "sport": "رياضة",
              "science": "علوم", "language": "لغة", "food": "مأكولات", "history": "تاريخ",
              "flags": "أعلام", "nature": "طبيعة", "general": "معلومات عامة"}

WEB_REPO_FILES = {
    ".gitignore": ".claude/\n.DS_Store\n.vercel\n",
    "README.md": """# Kalimat — website

Static site for the Kalimat (كلمات) Arabic crossword app: landing page, privacy policy,
general terms of use, support, and puzzle answers.

**Generated — do not edit here.** The sources live in the app repository
(`site-src/` and `tools/build_site.py`); run `python3 tools/build_site.py` there and commit
the result in this repo. Deployed as a static site (no build step).
""",
}

TASHKEEL = re.compile("[ً-ْٰـ\\s]")


def ar(n):
    return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def count(n, one, two, few, many):
    """Arabic number agreement: 1 word, 2 dual, 3-10 plural, 11+ singular accusative."""
    if n == 1: return one
    if n == 2: return two
    if 3 <= n % 100 <= 10: return f"{ar(n)} {few}"
    return f"{ar(n)} {many}"


def letters(answer):
    """Same as the app's ArabicText.normalise: drop tashkeel, tatweel and spaces."""
    return list(TASHKEEL.sub("", answer).replace("ٱ", "ا"))


def esc(s):
    return html.escape(s, quote=True)


# ---------------------------------------------------------------- layout

def page(path, title, description, heading, body, hero="small", base_url=None, extra_head=""):
    depth = path.count("/")
    up = "../" * depth
    canonical = ""
    if base_url:
        url = base_url.rstrip("/") + "/" + ("" if path == "index.html" else path)
        canonical = f'<link rel="canonical" href="{esc(url)}">\n<meta property="og:url" content="{esc(url)}">\n'
    og_image = f'{base_url.rstrip("/")}/icon.png' if base_url else f"{up}icon.png"
    hero_html = (
        f'<header class="hero{"" if hero == "big" else " small"}">\n'
        f'  <a href="{up}index.html"><img src="{up}icon.png" alt="أيقونة لعبة {APP}"></a>\n'
        f'  <h1>{heading}</h1>\n'
        + (f'  <p>كلمات متقاطعة بالعربية، بتعريفات من الخليج والعالم العربي، في لغز قصير تحلّه في دقائق.</p>\n'
           f'  <a class="button store" href="{STORE_URL}">حمّل اللعبة مجانًا من App Store</a>\n' if hero == "big" else "")
        + "</header>"
    )
    nav = [("index.html", "الرئيسية"), ("answers/index.html", "حلول الألغاز"),
           ("clues/index.html", "قاموس التعريفات"), ("print/index.html", "للطباعة"),
           ("privacy.html", "الخصوصية"), ("terms.html", "الشروط العامة"), ("support.html", "الدعم")]
    nav_html = "\n".join(
        f'    <a href="{up}{href}"{" aria-current=\"page\"" if href == path or ("/" in href and path.startswith(href.split("/")[0] + "/")) else ""}>{label}</a>'
        for href, label in nav)
    get_app = (
        f'  <aside class="lead get-app"><strong>لم تجرّب اللعبة بعد؟</strong> ٢٥٠ لغز كلمات متقاطعة وكلمات مخفية، '
        f'مجانًا ودون إنترنت. <a class="button" href="{STORE_URL}">حمّل «{APP}» من App Store</a></aside>\n'
        if "/" in path else "")
    return f"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="robots" content="index, follow">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{APP}">
<meta property="og:locale" content="ar_AR">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:image" content="{esc(og_image)}">
<meta name="twitter:card" content="summary">
<meta name="apple-itunes-app" content="app-id={APP_STORE_ID}">
{canonical}<meta name="theme-color" content="#3B2A5C">
<link rel="icon" href="{up}icon.png">
<link rel="apple-touch-icon" href="{up}apple-touch-icon.png">
<link rel="preload" href="{up}fonts/NotoNaskhArabic.woff" as="font" type="font/woff" crossorigin>
<link rel="stylesheet" href="{up}style.css">
{extra_head}</head>
<body>
<a class="skip" href="#main">تخطَّ إلى المحتوى</a>
{hero_html}

<main class="wrap" id="main">
  <nav class="top" aria-label="روابط الموقع">
{nav_html}
  </nav>
{body}
{get_app}</main>

<footer>
  <nav aria-label="روابط قانونية">
    <a href="{up}answers/index.html">حلول الألغاز</a> ·
    <a href="{up}clues/index.html">قاموس التعريفات</a> ·
    <a href="{up}print/index.html">كلمات متقاطعة للطباعة</a> ·
    <a href="{up}privacy.html">سياسة الخصوصية</a> ·
    <a href="{up}terms.html">الشروط العامة للاستخدام</a> ·
    <a href="{up}privacy.html#cookies">ملفات تعريف الارتباط</a> ·
    <a href="{up}support.html">الدعم</a> ·
    <a href="mailto:{EMAIL}">تواصل معنا</a>
  </nav>
  <nav class="en" lang="en" dir="ltr" aria-label="Legal links">
    <a href="{up}privacy.html#english">Privacy</a> · <a href="{up}terms.html#english">Terms of use</a> ·
    <a href="{up}privacy.html#en-cookies">Cookies</a> · <a href="{up}support.html#english">Support</a>
  </nav>
  <p>© ٢٠٢٦ <span dir="ltr">{PUBLISHER}</span></p>
</footer>
</body>
</html>
"""


def read_source(fname):
    with open(fname, encoding="utf-8") as f:
        text = f.read()
    meta = dict(re.findall(r"<!--(\w+):\s*(.*?)\s*-->", text.split("\n\n", 1)[0]))
    body = re.sub(r"\A(\s*<!--\w+:.*?-->\s*)+", "", text)
    for k in ("title", "description", "heading"):
        if k not in meta:
            raise SystemExit(f"{fname}: missing <!--{k}: ...-->")
    return meta, body


# ---------------------------------------------------------------- answers

def grid_html(level):
    h, w = level["height"], level["width"]
    cells = [[None] * w for _ in range(h)]
    for e in level["entries"]:
        r, c = e["row"], e["col"]
        for ch in letters(e["answer"]):
            cells[r][c] = ch
            if e["dir"] == "across":
                c += 1          # column 0 is the rightmost; across runs right to left
            else:
                r += 1
    rows = []
    for row in cells:
        tds = "".join(f'<td class="on">{esc(ch)}</td>' if ch else '<td></td>' for ch in row)
        rows.append(f"<tr>{tds}</tr>")
    return f'<table class="xgrid" aria-label="الشبكة محلولة">{"".join(rows)}</table>'


def entry_order(level):
    return sorted(level["entries"], key=lambda e: (e["dir"] != "across", e["row"], e["col"]))


def level_page(pack, level, prev_id, next_id, base_url):
    n = level["number"]
    entries = entry_order(level)
    title = f"حل كلمات متقاطعة لغز {n} – حزمة {pack['title_ar']} | {APP}"
    clues = "، ".join(e["clue_ar"] for e in entries[:2])
    description = (f"إجابات اللغز {ar(n)} من حزمة «{pack['title_ar']}» في لعبة {APP} للكلمات المتقاطعة: "
                   f"{count(len(entries), 'كلمة', 'كلمتان', 'كلمات', 'كلمة')}، منها: {clues}.")
    items = []
    for e in entries:
        cat = CATEGORIES.get(e.get("category"), "معلومات عامة")
        d = "أفقي" if e["dir"] == "across" else "عمودي"
        items.append(
            f'<details class="clue"><summary><span class="tag">{d} · {cat} · {count(len(letters(e["answer"])), "حرف واحد", "حرفان", "حروف", "حرفًا")}</span>'
            f'{esc(e["clue_ar"])}</summary><p class="answer">{esc(e["answer"])}</p>'
            f'<p><a href="../clues/{e["id"]}.html">صفحة هذا التعريف</a></p></details>')
    pager = []
    if prev_id:
        pager.append(f'<a href="{prev_id}.html" rel="prev">→ اللغز السابق</a>')
    pager.append(f'<a href="{pack["id"]}.html">كل ألغاز الحزمة</a>')
    if next_id:
        pager.append(f'<a href="{next_id}.html" rel="next">اللغز التالي ←</a>')
    body = f"""
  <p class="crumbs"><a href="index.html">حلول الألغاز</a> ‹ <a href="{pack['id']}.html">{esc(pack['title_ar'])}</a> ‹ اللغز {ar(n)}</p>
  <p class="lead">اضغط على التعريف لترى إجابته وحدها، أو افتح الشبكة كاملة في الأسفل.</p>
  {''.join(items)}
  <details class="full"><summary>أظهر الشبكة محلولة</summary>{grid_html(level)}</details>
  <nav class="pager" aria-label="التنقل بين الألغاز">{' '.join(pager)}</nav>
"""
    return page(f"answers/{level['id']}.html", title, description,
                f"حل اللغز {ar(n)}", body, base_url=base_url)


def pack_page(pack, base_url):
    rows = []
    for lv in pack["levels"]:
        first = entry_order(lv)[0]["clue_ar"]
        rows.append(f'<li><a href="{lv["id"]}.html"><strong>اللغز {ar(lv["number"])}</strong></a>'
                    f' <span class="muted">— {count(len(lv["entries"]), "كلمة", "كلمتان", "كلمات", "كلمة")}، أولها: {esc(first)}</span></li>')
    n_lv = count(len(pack['levels']), "لغز واحد", "لغزان", "ألغاز", "لغزًا")
    title = f"حلول حزمة {pack['title_ar']} – {n_lv} | {APP}"
    description = (f"إجابات كل ألغاز حزمة «{pack['title_ar']}» (الحزمة {ar(pack['order'])}) في لعبة {APP}: "
                   f"{n_lv} من الكلمات المتقاطعة العربية مع التعريفات.")
    body = f"""
  <p class="crumbs"><a href="index.html">حلول الألغاز</a> ‹ {esc(pack['title_ar'])}</p>
  <ol class="levels">{''.join(rows)}</ol>
"""
    return page(f"answers/{pack['id']}.html", title, description,
                f"حلول حزمة {esc(pack['title_ar'])}", body, base_url=base_url)


def hub_page(packs, ws_packs, base_url):
    def cards(ps):
        return "".join(
            f'<a class="card link" href="{p["id"]}.html"><h3>{ar(p["order"])}. {esc(p["title_ar"])}</h3>'
            f'<p>{count(len(p["levels"]), "لغز واحد", "لغزان", "ألغاز", "لغزًا")}</p></a>' for p in ps)
    total = sum(len(p["levels"]) for p in packs)
    ws_total = sum(len(p["levels"]) for p in ws_packs)
    body = f"""
  <p class="lead">علقت في لغز؟ اختر طريقة اللعب، ثم الحزمة، ثم رقم اللغز. كل إجابة مخفيّة حتى تضغط على تعريفها، فلن ترى إلا ما تحتاجه.</p>
  <h2 id="crossword">كلمات متقاطعة <span class="muted">({count(total, "لغز واحد", "لغزان", "ألغاز", "لغزًا")})</span></h2>
  <div class="grid">{cards(packs)}</div>
  <h2 id="wordsearch">كلمات مخفية <span class="muted">({count(ws_total, "لغز واحد", "لغزان", "ألغاز", "لغزًا")})</span></h2>
  <p class="muted">ابحث عن الكلمة في مربع الحروف وارسم خطًا فوقها: أفقيًا أو عموديًا أو قطريًا.</p>
  <div class="grid">{cards(ws_packs)}</div>
"""
    return page("answers/index.html",
                f"حلول ألغاز {APP} – الكلمات المتقاطعة والكلمات المخفية",
                f"إجابات كل ألغاز لعبة {APP}: {count(total, 'لغز', 'لغزان', 'ألغاز', 'لغزًا')} كلمات متقاطعة و"
                f"{count(ws_total, 'لغز', 'لغزان', 'ألغاز', 'لغزًا')} كلمات مخفية، مرتّبة حسب الحزمة ورقم اللغز.",
                "حلول الألغاز", body, base_url=base_url)


# ---------------------------------------------------------------- word search

DIRECTION_AR = {(0, 1): "أفقي", (1, 0): "عمودي", (1, 1): "قطري", (1, -1): "قطري"}


def load_wordsearch():
    """Word-search levels exactly as the app builds them: compile and run the app's own
    Swift generator (tools/export_wordsearch.swift). Falls back to the last export."""
    app = os.path.join(ROOT, "app")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            exe, out = os.path.join(tmp, "wsexport"), os.path.join(tmp, "ws.json")
            sources = [os.path.join(app, "tools", "export_wordsearch.swift"),
                       os.path.join(app, "Sources", "Models", "Content.swift")] + \
                sorted(glob.glob(os.path.join(app, "Sources", "Game", "*.swift")))
            subprocess.run(["swiftc", "-O", "-parse-as-library", *sources, "-o", exe],
                           check=True, capture_output=True)
            subprocess.run([exe, PACKS, out], check=True, capture_output=True)
            shutil.copyfile(out, WS_CACHE)
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"warning: word-search export failed ({e}); using {os.path.relpath(WS_CACHE, ROOT)}")
    with open(WS_CACHE, encoding="utf-8") as f:
        return json.load(f)


def ws_grid_html(level):
    owner = {}
    for i, e in enumerate(level["entries"]):
        for r, c in e["cells"]:
            owner.setdefault((r, c), i)
    rows = []
    for r, row in enumerate(level["grid"]):
        tds = "".join(f'<td class="hit w{owner[(r, c)] % 8}">{esc(ch)}</td>' if (r, c) in owner
                      else f"<td>{esc(ch)}</td>" for c, ch in enumerate(row))
        rows.append(f"<tr>{tds}</tr>")
    return f'<table class="xgrid ws" aria-label="مربع الحروف مع الكلمات ملوّنة">{"".join(rows)}</table>'


def ws_level_page(pack, level, prev_id, next_id, base_url):
    n = level["number"]
    entries = level["entries"]
    title = f"حل الكلمات الضائعة لغز {n} – حزمة {pack['title_ar']} | {APP}"
    clues = "، ".join(e["clue_ar"] for e in entries[:2])
    description = (f"إجابات لغز الكلمات المخفية {ar(n)} من حزمة «{pack['title_ar']}» في لعبة {APP}: "
                   f"{count(len(entries), 'كلمة', 'كلمتان', 'كلمات', 'كلمة')} في مربع "
                   f"{ar(level['size'])}×{ar(level['size'])}، منها: {clues}.")
    items = []
    for i, e in enumerate(entries):
        cat = CATEGORIES.get(e.get("category"), "معلومات عامة")
        d = DIRECTION_AR[(e["dr"], e["dc"])]
        items.append(
            f'<details class="clue"><summary><span class="tag"><i class="dot w{i % 8}"></i>{d} · {cat} · '
            f'{count(len(letters(e["answer"])), "حرف واحد", "حرفان", "حروف", "حرفًا")}</span>'
            f'{esc(e["clue_ar"])}</summary><p class="answer">{esc(e["answer"])}</p>'
            f'<p><a href="../clues/{e["id"]}.html">صفحة هذا التعريف</a></p></details>')
    pager = []
    if prev_id:
        pager.append(f'<a href="{prev_id}.html" rel="prev">→ اللغز السابق</a>')
    pager.append(f'<a href="{pack["id"]}.html">كل ألغاز الحزمة</a>')
    if next_id:
        pager.append(f'<a href="{next_id}.html" rel="next">اللغز التالي ←</a>')
    body = f"""
  <p class="crumbs"><a href="index.html#wordsearch">حلول الكلمات المخفية</a> ‹ <a href="{pack['id']}.html">{esc(pack['title_ar'])}</a> ‹ اللغز {ar(n)}</p>
  <p class="lead">اضغط على التعريف لترى إجابته واتجاهها، أو افتح المربع كاملًا في الأسفل، كل كلمة بلون.</p>
  {''.join(items)}
  <details class="full"><summary>أظهر المربع محلولًا</summary>{ws_grid_html(level)}</details>
  <nav class="pager" aria-label="التنقل بين الألغاز">{' '.join(pager)}</nav>
"""
    return page(f"answers/{level['id']}.html", title, description,
                f"حل الكلمات المخفية {ar(n)}", body, base_url=base_url)


def ws_pack_page(pack, base_url):
    rows = []
    for lv in pack["levels"]:
        rows.append(f'<li><a href="{lv["id"]}.html"><strong>اللغز {ar(lv["number"])}</strong></a>'
                    f' <span class="muted">— {count(len(lv["entries"]), "كلمة", "كلمتان", "كلمات", "كلمة")}، '
                    f'أولها: {esc(lv["entries"][0]["clue_ar"])}</span></li>')
    n_lv = count(len(pack["levels"]), "لغز واحد", "لغزان", "ألغاز", "لغزًا")
    title = f"حلول الكلمات المخفية – {pack['title_ar']} – {n_lv} | {APP}"
    description = (f"إجابات كل ألغاز الكلمات المخفية في حزمة «{pack['title_ar']}» (الحزمة {ar(pack['order'])}) "
                   f"في لعبة {APP}: {n_lv} مع التعريفات واتجاه كل كلمة.")
    body = f"""
  <p class="crumbs"><a href="index.html#wordsearch">حلول الكلمات المخفية</a> ‹ {esc(pack['title_ar'])}</p>
  <ol class="levels">{''.join(rows)}</ol>
"""
    return page(f"answers/{pack['id']}.html", title, description,
                f"كلمات مخفية: {esc(pack['title_ar'])}", body, base_url=base_url)



# ---------------------------------------------------------------- search pages (clues, printables)
# Built for what people type into Google: the clue itself ("عاصمة إيطاليا من 4 حروف") and
# "كلمات متقاطعة جاهزة للطباعة مع الحل". Western digits in titles, because that is how they are typed.

def n_letters(n):
    return {1: "حرف واحد", 2: "حرفين"}.get(n) or (f"{n} حروف" if n <= 10 else f"{n} حرفًا")


def ld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>\n"


def crumbs_ld(base_url, trail):
    if not base_url:
        return ""
    base = base_url.rstrip("/") + "/"
    return ld({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": base + rel}
        for i, (name, rel) in enumerate(trail)]})


def collect_clues(packs, ws_packs):
    """One record per clue id, with every puzzle it appears in."""
    clues = {}
    for kind, label, ps in (("x", "كلمات متقاطعة", packs), ("w", "كلمات مخفية", ws_packs)):
        for p in ps:
            for lv in p["levels"]:
                for e in lv["entries"]:
                    c = clues.setdefault(e["id"], {"id": e["id"], "clue": e["clue_ar"], "answer": e["answer"],
                                                   "category": e.get("category") or "general", "where": []})
                    c["where"].append((lv["id"], f"{label} – {p['title_ar']} – اللغز {lv['number']}"))
    for c in clues.values():
        c["n"] = len(letters(c["answer"]))
    return dict(sorted(clues.items()))


def clue_page(c, clues, base_url):
    ls, n, cat = letters(c["answer"]), c["n"], CATEGORIES.get(c["category"], "معلومات عامة")
    title = f"{c['clue']} من {n_letters(n)} – حل كلمات متقاطعة"
    description = (f"حل «{c['clue']}» من {n_letters(n)} في الكلمات المتقاطعة: الإجابة «{c['answer']}». "
                   f"تعريف من فئة {cat} في لعبة {APP}، مع تعريفات مشابهة وحلولها.")
    same_cat = [x for x in clues.values() if x["category"] == c["category"] and x["id"] != c["id"]]
    i = sum(1 for x in same_cat if x["id"] < c["id"])
    near = (same_cat[i:] + same_cat[:i])[:6]
    same_len = [x for x in clues.values() if x["n"] == n and x["id"] != c["id"] and x not in near]
    j = sum(1 for x in same_len if x["id"] < c["id"])
    more = (same_len[j:] + same_len[:j])[:6]
    li = lambda xs: "".join(f'<li><a href="{x["id"]}.html">{esc(x["clue"])}</a> <span class="muted">({n_letters(x["n"])})</span></li>' for x in xs)
    where = "".join(f'<li><a href="../answers/{lid}.html">{esc(label)}</a></li>' for lid, label in c["where"])
    body = f"""
  <p class="crumbs"><a href="index.html">قاموس التعريفات</a> ‹ <a href="{c['category']}.html">{cat}</a> ‹ <a href="len-{n}.html">من {n_letters(n)}</a></p>
  <div class="lead solve"><span class="tag">الحل من {n_letters(n)}</span><p class="answer">{esc(c['answer'])}</p>
  <p class="boxes" aria-hidden="true">{''.join(f'<span>{esc(ch)}</span>' for ch in ls)}</p></div>
  <p>«{esc(c['clue'])}» كلمة من {n_letters(n)}، تبدأ بحرف «{esc(ls[0])}» وتنتهي بحرف «{esc(ls[-1])}». هذا التعريف من فئة {cat} في لعبة {APP} للكلمات المتقاطعة والكلمات المخفية.</p>
  <h2>أين يظهر هذا التعريف؟</h2>
  <ul class="levels">{where}</ul>
  <h2>تعريفات أخرى من فئة {cat}</h2>
  <ul class="levels">{li(near)}</ul>
  <h2>تعريفات أخرى حلّها من {n_letters(n)}</h2>
  <ul class="levels">{li(more)}</ul>
"""
    head = crumbs_ld(base_url, [("قاموس التعريفات", "clues/index.html"), (cat, f"clues/{c['category']}.html"),
                                (c["clue"], f"clues/{c['id']}.html")])
    return page(f"clues/{c['id']}.html", title, description, f"{esc(c['clue'])} من {n_letters(n)}", body,
                base_url=base_url, extra_head=head)


def clue_list_page(rel, title, description, heading, crumb, items, base_url):
    rows = "".join(f'<li><a href="{x["id"]}.html">{esc(x["clue"])}</a> <span class="muted">({n_letters(x["n"])})</span></li>'
                   for x in sorted(items, key=lambda x: x["clue"]))
    body = f"""
  <p class="crumbs"><a href="index.html">قاموس التعريفات</a> ‹ {crumb}</p>
  <p class="lead">{count(len(items), "تعريف واحد", "تعريفان", "تعريفات", "تعريفًا")} مع الحل. اضغط على التعريف لترى إجابته.</p>
  <ul class="levels">{rows}</ul>
"""
    return page(rel, title, description, heading, body, base_url=base_url)


def clue_hub_page(clues, base_url):
    cats = collections.Counter(c["category"] for c in clues.values())
    lens = collections.Counter(c["n"] for c in clues.values())
    cat_cards = "".join(f'<a class="card link" href="{k}.html"><h3>{CATEGORIES.get(k, k)}</h3><p>{count(v, "تعريف", "تعريفان", "تعريفات", "تعريفًا")}</p></a>'
                        for k, v in sorted(cats.items(), key=lambda kv: -kv[1]))
    len_cards = "".join(f'<a class="card link" href="len-{k}.html"><h3>من {n_letters(k)}</h3><p>{count(v, "تعريف", "تعريفان", "تعريفات", "تعريفًا")}</p></a>'
                        for k, v in sorted(lens.items()))
    body = f"""
  <p class="lead">تبحث عن حل تعريف في الكلمات المتقاطعة؟ هنا {count(len(clues), "تعريف", "تعريفان", "تعريفات", "تعريفًا")} مع الحل وعدد الحروف، مرتّبة حسب الموضوع وحسب عدد حروف الإجابة.</p>
  <h2>حسب الموضوع</h2>
  <div class="grid">{cat_cards}</div>
  <h2>حسب عدد الحروف</h2>
  <div class="grid">{len_cards}</div>
"""
    return page("clues/index.html", f"حل الكلمات المتقاطعة: قاموس {len(clues)} تعريفًا مع الحل وعدد الحروف | {APP}",
                f"قاموس حلول الكلمات المتقاطعة بالعربية: {len(clues)} تعريفًا مع الإجابة وعدد الحروف، مرتّبة حسب الموضوع "
                f"(جغرافيا، دين، رياضة، تاريخ…) وحسب عدد الحروف من 2 إلى 8.",
                "قاموس تعريفات الكلمات المتقاطعة", body, base_url=base_url)


PRINT_BAR = ('<p class="noprint"><button class="button" type="button" onclick="document.querySelectorAll(\'details.solution\')'
             '.forEach(function(d){d.open=true});window.print()">اطبع اللغز أو احفظه PDF</button></p>')


def blank_grid_html(level):
    """Empty numbered grid. Returns the table and the number of each entry (by entry id)."""
    h, w = level["height"], level["width"]
    on = set()
    for e in level["entries"]:
        r, c = e["row"], e["col"]
        for _ in letters(e["answer"]):
            on.add((r, c))
            if e["dir"] == "across": c += 1
            else: r += 1
    starts = {rc: i + 1 for i, rc in enumerate(sorted({(e["row"], e["col"]) for e in level["entries"]}))}
    rows = []
    for r in range(h):
        tds = "".join((f'<td class="on">{f"<sup>{starts[(r, c)]}</sup>" if (r, c) in starts else ""}</td>'
                       if (r, c) in on else "<td></td>") for c in range(w))
        rows.append(f"<tr>{tds}</tr>")
    return (f'<table class="xgrid blank" aria-label="شبكة فارغة للحل">{"".join(rows)}</table>',
            {e["id"]: starts[(e["row"], e["col"])] for e in level["entries"]})


def print_level_page(pack, level, prev_id, next_id, base_url):
    n = level["number"]
    grid, num = blank_grid_html(level)
    def lst(d):
        es = sorted((e for e in level["entries"] if e["dir"] == d), key=lambda e: num[e["id"]])
        return "".join(f'<li value="{num[e["id"]]}">{esc(e["clue_ar"])} <span class="muted">({n_letters(len(letters(e["answer"])))})</span></li>' for e in es)
    pager = ([f'<a href="{prev_id}.html" rel="prev">→ اللغز السابق</a>'] if prev_id else []) + \
            ['<a href="index.html">كل الألغاز للطباعة</a>'] + \
            ([f'<a href="{next_id}.html" rel="next">اللغز التالي ←</a>'] if next_id else [])
    body = f"""
  <p class="crumbs noprint"><a href="index.html">كلمات متقاطعة للطباعة</a> ‹ {esc(pack['title_ar'])} ‹ اللغز {n}</p>
  {PRINT_BAR}
  <p class="printonly"><strong>كلمات متقاطعة – {esc(pack['title_ar'])} – اللغز {n}</strong> · لعبة «{APP}» على App Store</p>
  {grid}
  <div class="cluecols"><div><h2>أفقي</h2><ol class="numbered">{lst("across")}</ol></div>
  <div><h2>عمودي</h2><ol class="numbered">{lst("down")}</ol></div></div>
  <details class="full solution"><summary>الحل</summary>{grid_html(level)}</details>
  <nav class="pager noprint" aria-label="التنقل بين الألغاز">{' '.join(pager)}</nav>
"""
    return page(f"print/{level['id']}.html",
                f"كلمات متقاطعة للطباعة مع الحل – {pack['title_ar']} لغز {n} | {APP}",
                f"لغز كلمات متقاطعة عربي جاهز للطباعة أو الحفظ PDF: شبكة فارغة مرقّمة، {len(level['entries'])} تعريفات "
                f"أفقية وعمودية من حزمة «{pack['title_ar']}»، والحل في آخر الصفحة.",
                f"كلمات متقاطعة للطباعة: {esc(pack['title_ar'])} {n}", body, base_url=base_url)


def print_ws_page(pack, level, prev_id, next_id, base_url):
    n = level["number"]
    rows = "".join("<tr>" + "".join(f"<td>{esc(ch)}</td>" for ch in row) + "</tr>" for row in level["grid"])
    words = "".join(f"<li>{esc(e['answer'])}</li>" for e in level["entries"])
    pager = ([f'<a href="{prev_id}.html" rel="prev">→ اللغز السابق</a>'] if prev_id else []) + \
            ['<a href="index.html#wordsearch">كل الألغاز للطباعة</a>'] + \
            ([f'<a href="{next_id}.html" rel="next">اللغز التالي ←</a>'] if next_id else [])
    body = f"""
  <p class="crumbs noprint"><a href="index.html#wordsearch">الكلمات الضائعة للطباعة</a> ‹ {esc(pack['title_ar'])} ‹ اللغز {n}</p>
  {PRINT_BAR}
  <p class="printonly"><strong>الكلمات الضائعة – {esc(pack['title_ar'])} – اللغز {n}</strong> · لعبة «{APP}» على App Store</p>
  <p>ابحث عن الكلمات التالية في مربع الحروف: أفقيًا أو عموديًا أو قطريًا.</p>
  <ul class="wordlist">{words}</ul>
  <table class="xgrid ws" aria-label="مربع الحروف">{rows}</table>
  <details class="full solution"><summary>الحل</summary>{ws_grid_html(level)}</details>
  <nav class="pager noprint" aria-label="التنقل بين الألغاز">{' '.join(pager)}</nav>
"""
    return page(f"print/{level['id']}.html",
                f"لعبة الكلمات الضائعة للطباعة مع الحل – {pack['title_ar']} لغز {n} | {APP}",
                f"لغز الكلمات الضائعة (البحث عن الكلمات) بالعربية جاهز للطباعة أو الحفظ PDF: مربع {level['size']}×{level['size']} "
                f"و{len(level['entries'])} كلمات من حزمة «{pack['title_ar']}»، مع الحل.",
                f"الكلمات الضائعة للطباعة: {esc(pack['title_ar'])} {n}", body, base_url=base_url)


def print_hub_page(packs, ws_packs, base_url):
    def section(ps):
        return "".join(
            f'<h3>{esc(p["title_ar"])}</h3><p class="chips">' +
            " ".join(f'<a href="{lv["id"]}.html">لغز {lv["number"]}</a>' for lv in p["levels"]) + "</p>" for p in ps)
    total, ws_total = sum(len(p["levels"]) for p in packs), sum(len(p["levels"]) for p in ws_packs)
    body = f"""
  <p class="lead">{total} لغز كلمات متقاطعة و{ws_total} لغز كلمات ضائعة بالعربية، جاهزة للطباعة مجانًا مع الحل. افتح اللغز واضغط «اطبع»، أو اختر «حفظ بصيغة PDF» من نافذة الطباعة.</p>
  <h2 id="crossword">كلمات متقاطعة للطباعة مع الحل</h2>
  {section(packs)}
  <h2 id="wordsearch">الكلمات الضائعة للطباعة مع الحل</h2>
  {section(ws_packs)}
"""
    return page("print/index.html", f"كلمات متقاطعة جاهزة للطباعة مع الحل PDF – {total} لغزًا للكبار | {APP}",
                f"كلمات متقاطعة عربية جاهزة للطباعة مع الحل: {total} لغزًا للكبار و{ws_total} لغز كلمات ضائعة، "
                f"مجانًا، تُطبع مباشرة أو تُحفظ PDF.",
                "كلمات متقاطعة جاهزة للطباعة", body, base_url=base_url)


HOME_FAQ = [
    ("هل لعبة كلمات متقاطعة مجانية؟", "نعم، اللعبة مجانية بالكامل وتعرض إعلانات. لا اشتراك ولا حساب."),
    ("هل تعمل اللعبة بدون نت؟", "نعم، كل الألغاز الـ250 داخل اللعبة وتعمل دون إنترنت، في الطائرة أو في أي مكان."),
    ("هل الكلمات المتقاطعة مناسبة للكبار؟", "الألغاز مكتوبة للكبار واليافعين: تعريفات في الجغرافيا والتاريخ والدين واللغة والرياضة وثقافة الخليج، تتدرّج من السهل إلى الصعب."),
    ("ما الفرق بين الكلمات المتقاطعة والكلمات الضائعة؟", "في الكلمات المتقاطعة تقرأ التعريف وتكتب الكلمة في الشبكة. في الكلمات الضائعة (البحث عن الكلمات) تبحث عن الكلمة في مربع من الحروف وترسم خطًا فوقها."),
    ("أين أجد حل الكلمات المتقاطعة؟", "كل الحلول في صفحة حلول الألغاز مرتّبة برقم اللغز، وفي قاموس التعريفات تجد حل كل تعريف مع عدد حروفه."),
    ("هل أستطيع طباعة الألغاز؟", "نعم، كل الألغاز متاحة في صفحة «للطباعة» بشبكة فارغة وحلّ، وتُحفظ PDF من نافذة الطباعة."),
]


def home_extra(base_url):
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in HOME_FAQ)
    body = f"""
  <h2>أسئلة شائعة</h2>
  {faq}
"""
    head = ld({"@context": "https://schema.org", "@type": "MobileApplication", "name": "كلمات متقاطعة: ألغاز وذكاء",
               "alternateName": "Kalimat: Arabic Crossword", "operatingSystem": "iOS", "applicationCategory": "GameApplication",
               "inLanguage": "ar", "installUrl": STORE_URL, "url": base_url or STORE_URL,
               "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
               "author": {"@type": "Person", "name": PUBLISHER}}) + \
        ld({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in HOME_FAQ]})
    return body, head


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("SITE_BASE_URL", "https://mks-zakaria.github.io/kalimat"))
    args = ap.parse_args()

    # web/ (deployed on Vercel) is rebuilt from scratch: clear everything the build makes.
    # Refuse to run unless it really is the site folder of this repo, so a wrong path never
    # empties another folder.
    repo = os.path.dirname(ROOT)
    if not (os.path.isdir(os.path.join(repo, ".git")) and os.path.isfile(os.path.join(OUT, "app-ads.txt"))):
        raise SystemExit(f"{OUT} is not the kalimat site folder (expected web/app-ads.txt in the kalimat repo).")
    for name in os.listdir(OUT):
        if name in KEEP:
            continue
        target = os.path.join(OUT, name)
        shutil.rmtree(target) if os.path.isdir(target) and not os.path.islink(target) else os.remove(target)
    shutil.copytree(os.path.join(SRC, "static"), OUT, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(".claude", ".DS_Store", "__pycache__"))
    for name, text in WEB_REPO_FILES.items():
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(text)
    written = []

    def write(rel, text):
        dest = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            f.write(text)
        written.append(rel)

    for fname in sorted(glob.glob(os.path.join(SRC, "pages", "*.html"))):
        meta, body = read_source(fname)
        rel = os.path.basename(fname)
        extra = ""
        if rel == "index.html":
            more, extra = home_extra(args.base_url)
            body += more
        write(rel, page(rel, meta["title"], meta["description"], meta["heading"], body,
                        hero=meta.get("hero", "small"), base_url=args.base_url, extra_head=extra))

    packs = []
    for f in sorted(glob.glob(os.path.join(PACKS, "*.json"))):
        with open(f, encoding="utf-8") as fh:
            packs.append(json.load(fh))
    packs.sort(key=lambda p: p["order"])
    all_levels = [(p, lv) for p in packs for lv in p["levels"]]
    for i, (p, lv) in enumerate(all_levels):
        prev_id = all_levels[i - 1][1]["id"] if i > 0 else None
        next_id = all_levels[i + 1][1]["id"] if i + 1 < len(all_levels) else None
        write(f"answers/{lv['id']}.html", level_page(p, lv, prev_id, next_id, args.base_url))
    for p in packs:
        write(f"answers/{p['id']}.html", pack_page(p, args.base_url))
    ws_packs = load_wordsearch()
    ws_levels = [(p, lv) for p in ws_packs for lv in p["levels"]]
    for i, (p, lv) in enumerate(ws_levels):
        prev_id = ws_levels[i - 1][1]["id"] if i > 0 else None
        next_id = ws_levels[i + 1][1]["id"] if i + 1 < len(ws_levels) else None
        write(f"answers/{lv['id']}.html", ws_level_page(p, lv, prev_id, next_id, args.base_url))
    for p in ws_packs:
        write(f"answers/{p['id']}.html", ws_pack_page(p, args.base_url))
    write("answers/index.html", hub_page(packs, ws_packs, args.base_url))

    clues = collect_clues(packs, ws_packs)
    for c in clues.values():
        write(f"clues/{c['id']}.html", clue_page(c, clues, args.base_url))
    for cat in sorted({c["category"] for c in clues.values()}):
        name, items = CATEGORIES.get(cat, cat), [c for c in clues.values() if c["category"] == cat]
        write(f"clues/{cat}.html", clue_list_page(
            f"clues/{cat}.html", f"حل كلمات متقاطعة {name}: {len(items)} تعريفًا مع الحل | {APP}",
            f"حلول تعريفات الكلمات المتقاطعة في موضوع {name}: {len(items)} تعريفًا مع الإجابة وعدد الحروف.",
            f"كلمات متقاطعة: {name}", name, items, args.base_url))
    for n in sorted({c["n"] for c in clues.values()}):
        items = [c for c in clues.values() if c["n"] == n]
        write(f"clues/len-{n}.html", clue_list_page(
            f"clues/len-{n}.html", f"كلمات متقاطعة من {n_letters(n)}: {len(items)} تعريفًا مع الحل | {APP}",
            f"تعريفات كلمات متقاطعة حلّها من {n_letters(n)}: {len(items)} تعريفًا مع الإجابة، مرتّبة أبجديًا.",
            f"حلول من {n_letters(n)}", f"من {n_letters(n)}", items, args.base_url))
    write("clues/index.html", clue_hub_page(clues, args.base_url))

    for i, (p, lv) in enumerate(all_levels):
        write(f"print/{lv['id']}.html", print_level_page(
            p, lv, all_levels[i - 1][1]["id"] if i else None,
            all_levels[i + 1][1]["id"] if i + 1 < len(all_levels) else None, args.base_url))
    for i, (p, lv) in enumerate(ws_levels):
        write(f"print/{lv['id']}.html", print_ws_page(
            p, lv, ws_levels[i - 1][1]["id"] if i else None,
            ws_levels[i + 1][1]["id"] if i + 1 < len(ws_levels) else None, args.base_url))
    write("print/index.html", print_hub_page(packs, ws_packs, args.base_url))

    if args.base_url:
        base = args.base_url.rstrip("/")
        today = datetime.date.today().isoformat()
        urls = "\n".join(f"  <url><loc>{base}/{'' if r == 'index.html' else r}</loc><lastmod>{today}</lastmod></url>" for r in sorted(written))
        write("sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n'
                             f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n')
        write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")

    print(f"web/: {len(written)} pages ({len(all_levels)} crossword + {len(ws_levels)} word-search answer pages)"
          + ("" if args.base_url else " — no --base-url, so no canonical links or sitemap"))


if __name__ == "__main__":
    main()
