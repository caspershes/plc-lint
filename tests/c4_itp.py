#!/usr/bin/env python3
"""
Тестовый ИТП на CODESYS 4 (tools/c4_itp.py): замер линтера на программе, похожей на
настоящую, а не на синтетике по одной ошибке в строке.

  1. itp_clean (собирается c4-cli без ошибок и предупреждений): по коду — ни одной
     находки уровня high/medium; допустимы только проектные (нет функций неявного
     контроля) и мелочи;
  2. itp_bugs: каждая ошибка из BUGS / LD_BUGS, у которой есть правило, найдена на
     своей строке; сторожевой таймер — тоже;
  3. известные пропуски (MISSED) записаны явно: когда правило научится их ловить, тест
     покраснеет — тогда перенести ошибку в «ловится»;
  4. логические ошибки без правила (None в BUGS) не порождают выдуманных находок.

Запуск: .venv/bin/python tests/c4_itp.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import engine  # noqa: E402

FX = next(p for p in (os.path.join(HERE, "fixtures", "c4"), os.path.join(ROOT, "examples", "c4"))
          if os.path.isdir(p))
APP = "Application.iecapp^/"
PROFILES = ["heating"]

# пропуски на 02.12.2026 и почему
MISSED = {
}
# пойманные: правило → (файл, строка в исходном файле или None для проектных)
CAUGHT = {
    "uncalled-timer": ("FB_PumpPair.fb.st", None),
    "timer-zero-pt": ("Makeup.prg.ld", "T#0S"),
    "undeclared-variable": ("Makeup.prg.ld", "io.bDryRn"),
    "watchdog-disabled": (None, None),
    # до 02.12.2026 молчало: ELSE вложенного IF засчитывался как ветка CASE
    "case-without-else": ("Heating.prg.st", None),
    # до 02.12.2026 молчало: видело только литеральный индекс, не границу цикла FOR
    "array-bounds": ("F_HeatCurve.fn.st", None),
    # до 02.12.2026 молчало: знало только дискретное «открыть := TRUE», не аналог 100.0
    "heating-dhw-fault-opens": ("Dhw.prg.st", None),
}

fail = 0


def check(cond, msg):
    global fail
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        fail += 1
    return cond


def network_at(project, rel, line):
    """Текст сети LD, в которой стоит строка: находка LD указывает на катушку или блок
    своей цепи (там стоит её ST), а ошибка может быть в контакте той же цепи."""
    with open(os.path.join(project, APP + rel), encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    starts = [i for i, ln in enumerate(lines) if '"$type": "Network"' in ln]
    lo = max([i for i in starts if i < line] or [0])
    hi = min([i for i in starts if i >= line] or [len(lines)])
    return "\n".join(lines[lo:hi])


print("1. чистый ИТП")
clean = engine.analyze_c4(os.path.join(FX, "itp_clean.fbsdev"), profiles=PROFILES)
serious = [(f.rule, f.file, f.line) for f in clean.findings
           if f.severity in ("high", "medium") and f.rule != "missing-implicit-checks"]
check(not serious, f"нет находок high/medium по коду: {serious}")
check(not getattr(clean, "notes", None), f"всё разобрано: {getattr(clean, 'notes', None)}")
check(clean.pou_count == 8, f"POU: {clean.pou_count}")

print("2. ИТП с ошибками")
bugs_dir = os.path.join(FX, "itp_bugs.fbsdev")
bugs = engine.analyze_c4(bugs_dir, profiles=PROFILES)
by_rule = {}
for f in bugs.findings:
    by_rule.setdefault(f.rule, []).append(f)
for rule, (rel, needle) in CAUGHT.items():
    hits = by_rule.get(rule, [])
    if not check(hits, f"{rule}: найдено"):
        continue
    f = hits[0]
    if rel:
        check((f.file or "").endswith(rel), f"  файл {f.file}")
    if needle:
        check(f.line and needle in network_at(bugs_dir, rel, f.line),
              f"  строка {f.line} — в цепи с «{needle}»")

print("3. известные пропуски")
for rule, why in MISSED.items():
    check(rule not in by_rule, f"{rule} пока не ловится ({why})")

print("4. логика без правила — без выдуманных находок")
extra = sorted({f.rule for f in bugs.findings} - set(CAUGHT)
               - {"missing-implicit-checks", "magic-number"})
check(not extra, f"лишних правил нет: {extra}")

print()
print("C4 ITP OK" if not fail else f"C4 ITP: {fail} провал(ов)")
sys.exit(1 if fail else 0)
