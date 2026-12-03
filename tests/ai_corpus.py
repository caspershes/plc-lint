#!/usr/bin/env python3
"""
Замер на ИИ-коде (tools/ai_corpus.py): типичные привычки помощников-нейросетей из других
языков — через `lint_st`, как его вызывает помощник по MCP.

Что компилятор CODESYS 4 делает с каждым фрагментом, снято на c4-cli 1.1.0.0 (02.12.2026) и
записано в COMPILES: тест его не перезапускает, компилятора в CI нет.

  1. каждый фрагмент, который CODESYS не компилирует, ловится правилом из CAUGHT — кроме
     явно записанных пропусков MISSED (когда правило научится, тест покраснеет);
  2. каждый фрагмент, который компилируется, но содержит ошибку, ловится тоже;
  3. фрагменты без ошибки не дают находок high/medium.

Запуск: .venv/bin/python tests/ai_corpus.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ai_corpus  # noqa: E402

# компилируется ли фрагмент (c4-cli 1.1.0.0, tools/ai_corpus.py без --no-compile)
COMPILES = {"ton-not-called", "for-off-by-one", "int-div-real", "bool-lower", "one-line"}
# правило, которое обязано поймать фрагмент
CAUGHT = {
    "ne-bang": "foreign-syntax", "eq-double": "foreign-syntax", "and-amp": "foreign-syntax",
    "plus-eq": "foreign-syntax", "else-if": "foreign-syntax", "return-value": "foreign-syntax",
    "hash-comment": "foreign-syntax", "time-literal": "foreign-syntax",
    "while-cond-paren": "foreign-syntax", "var-in-body": "foreign-syntax",
    "ton-positional": "fb-preset-missing", "undeclared": "undeclared-variable",
    # компилируются, но это ошибки
    "ton-not-called": "uncalled-timer", "for-off-by-one": "array-bounds",
    "int-div-real": "int-division",
}
# не компилируются, а линтер молчит: нужна проверка типов (02.12.2026)
MISSED = {
    "pow-func": "неизвестная функция: вызовы X( не проверяются, это может быть библиотека",
    "string-plus": "строки через +: нужны типы выражения",
    "bool-arith": "BOOL в арифметике: нужны типы выражения",
    "real-to-int": "REAL в INT без преобразования: нужны типы выражения",
}
CLEAN = {"bool-lower", "one-line"}

fail = 0


def check(cond, msg):
    global fail
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        fail += 1


ids = {c[0] for c in ai_corpus.CASES}
check(ids == set(CAUGHT) | set(MISSED) | CLEAN, f"каждый фрагмент размечен: {sorted(ids ^ (set(CAUGHT) | set(MISSED) | CLEAN))}")
res = {cid: ai_corpus.lint_case(code) for cid, _k, _w, code in ai_corpus.CASES}

print("1–2. ловится")
for cid, rule in CAUGHT.items():
    check(rule in res[cid].get("rules", []), f"{cid}: {rule} ({res[cid]})")

print("3. известные пропуски")
for cid, why in MISSED.items():
    check(cid not in COMPILES and not res[cid].get("rules"), f"{cid}: пока молчит — {why}")

print("4. без ошибки — без находок high/medium")
for cid in CLEAN:
    check(cid in COMPILES and res[cid].get("high") == 0 and res[cid].get("medium") == 0, f"{cid}: {res[cid]}")

n_bad = len(ids - COMPILES)
n_hit = len([c for c in CAUGHT if c not in COMPILES])
print(f"\nне компилируются: {n_bad}, ловит lint_st: {n_hit}; "
      f"компилируются с ошибкой: {len(COMPILES - CLEAN)}, ловит: {len([c for c in CAUGHT if c in COMPILES])}")
print("AI CORPUS OK" if not fail else f"AI CORPUS: {fail} провал(ов)")
sys.exit(1 if fail else 0)
