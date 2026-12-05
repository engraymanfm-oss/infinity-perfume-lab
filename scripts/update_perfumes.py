#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Infinity Perfume — صيانة مكتبة العطور والنوتات وفحص المنصة.

يُشغَّل يدويًا من Infinity Dashboard (workflow_dispatch.inputs.section):

  library : تدقيق كتالوج العطور داخل index.html (const DATA) — التكرار، الصور
            الناقصة، سلامة النوتات — ويضيف أي عطر جديد موثّق من scripts/perfumes-new.json
            (شرط: صورة img/<id>.webp موجودة فعليًا وفيه كل الحقول) ثم يكتب
            data/library-status.json بالطابع الزمني والأرقام.
  notes   : يبني فهرس النوتات والمكونات (طبقة · عائلة) ويتحقق من تطابق العائلة
            مع قائمة FAM داخل الصفحة، ويكتب data/notes-index.json.
  verify  : فحص سلامة المنصة (HTML · JS · الأيقونات · Service Worker) عبر
            scripts/check-site.js ويفشل بخطأ صريح إن كُسر شيء.

لا يُعاد كتابة index.html إلا إذا تغيّرت المكتبة فعلًا (إضافة عطر جديد)،
وكل إضافة تُحفظ بصيغة الصفحة نفسها (JSON مضغوط) فلا يتغيّر التخطيط.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "index.html"
DATA_DIR = ROOT / "data"
NEW_PERFUMES = ROOT / "scripts" / "perfumes-new.json"
RIYADH = timezone(timedelta(hours=3))
SECTIONS = ("library", "notes", "verify")


def now() -> str:
    return datetime.now(RIYADH).strftime("%Y-%m-%d %H:%M")


def chosen_section() -> str:
    val = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()
    for i, a in enumerate(sys.argv[1:]):
        if a == "--section" and i + 2 < len(sys.argv):
            val = sys.argv[i + 2].strip().lower()
        elif a.startswith("--section="):
            val = a.split("=", 1)[1].strip().lower()
    return val if val in SECTIONS else "library"


def extract_literal(html: str, name: str) -> tuple[int, int, str]:
    """يرجع (بداية، نهاية، النص) لمصفوفة/كائن JSON معلن بالشكل const NAME=...; مع تجاهل الأقواس داخل النصوص."""
    m = re.search(r"const\s+" + re.escape(name) + r"\s*=\s*", html)
    if not m:
        raise SystemExit(f"!! const {name} غير موجود في index.html")
    start = m.end()
    opener = html[start]
    if opener not in "[{":
        raise SystemExit(f"!! const {name} ليس مصفوفة أو كائنًا")
    depth, i, in_str, esc = 0, start, False, False
    while i < len(html):
        c = html[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
            if depth == 0:
                return start, i + 1, html[start:i + 1]
        i += 1
    raise SystemExit(f"!! const {name} غير مغلق")


def load_families(html: str) -> list[str]:
    m = re.search(r"const\s+FAM\s*=\s*(\[[^\]]*\])", html)
    return json.loads(m.group(1)) if m else []


def load_items(html: str) -> list[dict]:
    _, _, body = extract_literal(html, "DATA")
    return json.loads(body)


def save_items(html: str, items: list[dict]) -> str:
    a, b, _ = extract_literal(html, "DATA")
    return html[:a] + json.dumps(items, ensure_ascii=False, separators=(",", ":")) + html[b:]


def record(name: str, payload: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / f"{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


# ─────────────────────────────── library ───────────────────────────────
def audit(items: list[dict], fams: list[str]) -> dict:
    ids, dupes = set(), []
    missing_img, bad_notes, bad_fam, empty = [], [], [], []
    by_gender: dict[str, int] = {}
    for it in items:
        pid = str(it.get("id") or "")
        if not pid:
            empty.append(it.get("n") or "?")
            continue
        if pid in ids:
            dupes.append(pid)
        ids.add(pid)
        by_gender[it.get("g") or "?"] = by_gender.get(it.get("g") or "?", 0) + 1
        img = it.get("img") or ""
        if not img:
            missing_img.append(pid)
        elif not (ROOT / img).exists():
            missing_img.append(f"{pid}:{img}")
        nt = it.get("nt")
        if not isinstance(nt, list) or not nt:
            bad_notes.append(f"{pid}: بلا نوتات")
            continue
        for n in nt:
            if not isinstance(n, list) or len(n) < 2:
                bad_notes.append(f"{pid}: نوتة غير صالحة")
                break
            if n[1] not in (0, 1, 2):
                bad_notes.append(f"{pid}: طبقة {n[1]}")
                break
            if len(n) > 2 and fams and not (isinstance(n[2], int) and 0 <= n[2] < len(fams)):
                bad_fam.append(f"{pid}:{n[0]}")
    return {"total": len(items), "unique_ids": len(ids), "dupes": dupes[:10],
            "by_gender": by_gender, "missing_img": missing_img[:10],
            "bad_notes": bad_notes[:10], "bad_family": bad_fam[:10], "empty": empty[:10]}


def add_new(html: str, items: list[dict]) -> tuple[str, list[str]]:
    """يضيف عطورًا موثّقة من scripts/perfumes-new.json إن كانت كاملة وصورها موجودة."""
    if not NEW_PERFUMES.exists():
        return html, []
    try:
        incoming = json.loads(NEW_PERFUMES.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"   !! perfumes-new.json غير صالح: {exc}", file=sys.stderr)
        return html, []
    if not isinstance(incoming, list):
        return html, []
    have = {str(it.get("id")) for it in items}
    required = ("id", "n", "b", "y", "g", "f", "nt", "img")
    added = []
    for it in incoming:
        if not isinstance(it, dict) or any(k not in it for k in required):
            continue
        if str(it["id"]) in have:
            continue
        if not (ROOT / str(it["img"])).exists():
            print(f"   · تخطي {it.get('n')}: صورة {it.get('img')} غير موجودة", file=sys.stderr)
            continue
        items.insert(0, it)
        have.add(str(it["id"]))
        added.append(str(it["n"]))
    if added:
        html = save_items(html, items)
    return html, added


def section_library() -> int:
    html = INDEX.read_text(encoding="utf-8")
    fams = load_families(html)
    items = load_items(html)
    html2, added = add_new(html, items)
    if html2 != html:
        INDEX.write_text(html2, encoding="utf-8")
        html = html2
        items = load_items(html)
    report = audit(items, fams)
    report.update({"at": now(), "added": added, "families": len(fams)})
    record("library-status", report)
    print(f"· مكتبة العطور: {report['total']} عطرًا ({report['unique_ids']} معرّفًا) · "
          f"أُضيف {len(added)} · {report['by_gender']} · {now()}")
    for k in ("dupes", "missing_img", "bad_notes", "bad_family"):
        if report[k]:
            print(f"   ! {k}: {report[k]}", file=sys.stderr)
    return 0


# ─────────────────────────────── notes ───────────────────────────────
def section_notes() -> int:
    html = INDEX.read_text(encoding="utf-8")
    fams = load_families(html)
    items = load_items(html)
    index: dict[str, dict] = {}
    issues = []
    for it in items:
        for n in it.get("nt") or []:
            if not isinstance(n, list) or len(n) < 2:
                continue
            name, layer = str(n[0]).strip(), n[1]
            fid = n[2] if len(n) > 2 and isinstance(n[2], int) else None
            if not name:
                issues.append({"id": it.get("id"), "issue": "نوتة بلا اسم"})
                continue
            slot = index.setdefault(name, {"n": name, "count": 0, "layers": [0, 0, 0],
                                           "families": []})
            slot["count"] += 1
            if layer in (0, 1, 2):
                slot["layers"][layer] += 1
            else:
                issues.append({"id": it.get("id"), "note": name, "issue": f"طبقة {layer}"})
            if fid is not None and fams:
                if 0 <= fid < len(fams):
                    fam = fams[fid]
                    if fam not in slot["families"]:
                        slot["families"].append(fam)
                else:
                    issues.append({"id": it.get("id"), "note": name, "issue": f"عائلة {fid} خارج القائمة"})
    mixed = [s for s in index.values() if sum(1 for c in s["layers"] if c) > 1]
    notes = sorted(index.values(), key=lambda s: (-s["count"], s["n"]))
    top = [{"n": s["n"], "count": s["count"], "families": s["families"]} for s in notes[:40]]
    record("notes-index", {"at": now(), "notes": len(notes),
                           "perfumes": len(items), "top": top,
                           "mixed_layer": [s["n"] for s in mixed[:20]],
                           "issues": issues[:20]})
    print(f"· النوتات: {len(notes)} نوتة مختلفة في {len(items)} عطرًا · "
          f"طبقات مختلطة {len(mixed)} · مشاكل {len(issues)} · {now()}")
    for i in issues[:5]:
        print(f"   ! {i}", file=sys.stderr)
    return 0


# ─────────────────────────────── verify ───────────────────────────────
def _node() -> str | None:
    import shutil
    return shutil.which("node") or shutil.which("nodejs")


def check_site() -> tuple[list[str], list[str]]:
    """فحص بنيوي للصفحة والأيقونات وSW، مع فحص صياغة JS بـ node --check إن توفر node."""
    import tempfile
    ok, fails = [], []
    html = INDEX.read_text(encoding="utf-8")
    if len(html) < 200_000:
        fails.append(f"index.html صغير بشكل غير متوقع ({len(html)} حرفًا)")
    for marker in ('dir="rtl"', "manifest.webmanifest", "serviceWorker", "const DATA", "const PLIB", "<title>"):
        if marker not in html:
            fails.append(f"index.html: علامة أساسية غائبة — {marker}")
    if html.count("<script") != html.count("</script>"):
        fails.append("index.html: عدد <script> لا يساوي </script>")

    # ملفات محلية مُشار إليها (نتجاهل مسارات القوالب وقيم JS داخل النص)
    refs = {u for u in re.findall(r'(?:src|href)\s*=\s*"([^"#?]+)"', html)
            if not re.match(r"^(https?:|mailto:|tel:|data:|javascript:|//)", u, re.I)
            and not re.search(r"[\s'\"`$+{}()]", u)}
    for u in refs:
        p = (INDEX.parent / u.replace("./", "", 1)).resolve()
        if not p.exists():
            fails.append(f"index.html: ملف مُشار إليه غير موجود — {u}")
    ok.append(f"index.html: {len(refs)} ملفًا محليًا مشارًا إليه")

    # صياغة السكربتات المضمّنة
    node = _node()
    scripts = [m.group(2) for m in re.finditer(r"<script([^>]*)>([\s\S]*?)</script>", html, re.I)
               if "src" not in m.group(1) and m.group(2).strip()
               and "module" not in m.group(1) and not re.match(r"\s*(import|export)\s", m.group(2))]
    if node:
        with tempfile.TemporaryDirectory() as tmp:
            for i, src in enumerate(scripts, 1):
                f = Path(tmp) / f"inline-{i}.js"
                f.write_text(src, encoding="utf-8")
                r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
                if r.returncode != 0:
                    first = (r.stderr or "").strip().splitlines()[:3]
                    fails.append(f"index.html: سكربت {i} فيه خطأ JS — {' / '.join(first)}")
        ok.append(f"index.html: {len(scripts)} سكربت مضمّن فُحص بـ node --check")
    else:
        ok.append(f"index.html: {len(scripts)} سكربت مضمّن (node غير مثبت محليًا — الفحص في الوركفلو)")

    # manifest وأيقوناته
    try:
        man = json.loads((ROOT / "manifest.webmanifest").read_text(encoding="utf-8"))
        for ic in man.get("icons") or []:
            if not (ROOT / ic.get("src", "")).exists():
                fails.append(f"manifest: أيقونة غير موجودة — {ic.get('src')}")
        ok.append(f"manifest: {len(man.get('icons') or [])} أيقونة")
    except Exception as exc:  # noqa: BLE001
        fails.append(f"manifest.webmanifest غير صالح — {exc}")

    # Service Worker وملفات الكاش
    try:
        sw = (ROOT / "sw.js").read_text(encoding="utf-8")
        m = re.search(r"const\s+SHELL\s*=\s*\[([\s\S]*?)\]", sw)
        if not m:
            fails.append("sw.js: قائمة SHELL غير موجودة")
        else:
            files = [s for s in re.findall(r"['\"]([^'\"]+)['\"]", m.group(1))
                     if s and s != "./" and not s.startswith(("/", "http"))]
            for f in files:
                if not (ROOT / f.replace("./", "", 1)).exists():
                    fails.append(f"sw.js: ملف SHELL غير موجود — {f}")
            ok.append(f"sw.js: {len(files)} ملفًا في SHELL")
    except Exception as exc:  # noqa: BLE001
        fails.append(f"sw.js غير مقروء — {exc}")

    for d in ("icons", "img", "fonts"):
        if not (ROOT / d).is_dir():
            fails.append(f"مجلد مفقود — {d}/")
    if (ROOT / "img").is_dir() and len(list((ROOT / "img").iterdir())) < 10:
        fails.append("img/: صور قليلة جدًا")
    return ok, fails


def section_verify() -> int:
    ok, fails = check_site()
    for line in ok:
        print("   ✓ " + line)
    if fails:
        for line in fails:
            print("   ✗ " + line, file=sys.stderr)
        record("verify-status", {"at": now(), "result": "fail", "fails": fails[:20]})
        print("!! فحص المنصة أخفق — راجع الأسطر أعلاه", file=sys.stderr)
        return 1
    record("verify-status", {"at": now(), "result": "pass"})
    print(f"· فحص المنصة: سليم · {now()}")
    return 0


def main() -> int:
    section = chosen_section()
    if not INDEX.exists():
        print(f"!! {INDEX} غير موجود", file=sys.stderr)
        return 1
    print(f"· Infinity Perfume — قسم {section}")
    return {"library": section_library, "notes": section_notes, "verify": section_verify}[section]()


if __name__ == "__main__":
    sys.exit(main())
