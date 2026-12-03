#!/usr/bin/env python3
"""Замер на ИИ-коде: что CODESYS 4 не скомпилирует, а `lint_st` (MCP) пропустит, и где
линтер шумит на обычном стиле ИИ-помощника.

Два вида фрагментов (в отчёте раздельно):
  slip — одна типичная привычка из других языков (Python, C, JS), засеяна нарочно;
  task — обычное решение типовой задачи ИТП в манере помощника, без нарочных ошибок.

Каждый фрагмент — PROGRAM, вызываемая из PLC_PRG проекта CODESYS 4; проект собирается
компилятором (`~/opt/codesys-4/c4build.sh`, если он есть) и проверяется `lint_st` — так,
как его вызывает помощник.

Запуск: .venv/bin/python tools/ai_corpus.py [--no-compile] [-o out.json]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import c4_fixtures  # noqa: E402
import mcp_server  # noqa: E402

C4BUILD = os.path.expanduser("~/opt/codesys-4/c4build.sh")


def prg(body, decl="", name="P_Test"):
    return f"PROGRAM {name}\nVAR\n{decl}END_VAR\n{body}END_PROGRAM\n"


# (id, вид, что это, код)
CASES = [
    # ---------- привычки из других языков ----------
    ("ne-bang", "slip", "!= вместо <>",
     prg("IF iA != iB THEN\n    bOut := TRUE;\nEND_IF\n", "    iA, iB : INT;\n    bOut : BOOL;\n")),
    ("eq-double", "slip", "== вместо =",
     prg("IF iMode == 2 THEN\n    bOut := TRUE;\nEND_IF\n", "    iMode : INT;\n    bOut : BOOL;\n")),
    ("and-amp", "slip", "&& и || вместо AND и OR",
     prg("bOut := bA && (bB || bC);\n", "    bA, bB, bC, bOut : BOOL;\n")),
    ("plus-eq", "slip", "x += 1",
     prg("iCount += 1;\n", "    iCount : INT;\n")),
    ("else-if", "slip", "ELSE IF вместо ELSIF (один END_IF)",
     prg("IF iA > 10 THEN\n    iB := 1;\nELSE IF iA > 5 THEN\n    iB := 2;\nEND_IF\n",
         "    iA, iB : INT;\n")),
    ("return-value", "slip", "RETURN со значением в функции",
     "FUNCTION F_Scale : REAL\nVAR_INPUT\n    rIn : REAL;\nEND_VAR\nRETURN rIn * 2.0;\nEND_FUNCTION\n"),
    ("hash-comment", "slip", "комментарий через #",
     prg("# включить насос\nbPump := TRUE;\n", "    bPump : BOOL;\n")),
    ("pow-func", "slip", "POW вместо EXPT",
     prg("rY := POW(rX, 2.0);\n", "    rX, rY : REAL;\n")),
    ("string-plus", "slip", "строки через + вместо CONCAT",
     prg("sMsg := 'Насос ' + sName;\n", "    sMsg, sName : STRING;\n")),
    ("bool-arith", "slip", "BOOL в арифметике",
     prg("iCount := iCount + bFlag;\n", "    iCount : INT;\n    bFlag : BOOL;\n")),
    ("real-to-int", "slip", "REAL в INT без преобразования",
     prg("iPos := rPos;\n", "    iPos : INT;\n    rPos : REAL;\n")),
    ("ton-positional", "slip", "вызов TON позиционно",
     prg("tDelay(bStart, T#5S);\nbOut := tDelay.Q;\n", "    tDelay : TON;\n    bStart, bOut : BOOL;\n")),
    ("ton-not-called", "slip", "TON: вход задан полем, сам таймер не вызван",
     prg("tDelay.IN := bStart;\ntDelay.PT := T#5S;\nbOut := tDelay.Q;\n",
         "    tDelay : TON;\n    bStart, bOut : BOOL;\n")),
    ("var-in-body", "slip", "объявление переменной в теле",
     prg("iA := 1;\nVAR\n    iTmp : INT;\nEND_VAR\niTmp := iA;\n", "    iA : INT;\n")),
    ("undeclared", "slip", "переменная не объявлена",
     prg("bAlarm := rTemp > rLimit;\n", "    rTemp, rLimit : REAL;\n")),
    ("for-off-by-one", "slip", "цикл с 0 по массиву с 1",
     prg("FOR i := 0 TO 9 DO\n    aVal[i] := 0;\nEND_FOR\n", "    aVal : ARRAY[1..10] OF INT;\n    i : INT;\n")),
    ("time-literal", "slip", "время без T#",
     prg("tDelay(IN := bStart, PT := 5s);\n", "    tDelay : TON;\n    bStart : BOOL;\n")),
    ("bool-lower", "slip", "true/false строчными",
     prg("bOut := true;\n", "    bOut : BOOL;\n")),
    ("while-cond-paren", "slip", "WHILE без DO, в скобках как в C",
     prg("WHILE (i < 10)\n    i := i + 1;\nEND_WHILE\n", "    i : INT;\n")),
    ("int-div-real", "slip", "INT / INT в REAL (дробная часть теряется)",
     prg("rRatio := iA / iB;\n", "    iA, iB : INT := 1;\n    rRatio : REAL;\n")),
    ("one-line", "slip", "всё в одну строку (стиль помощника, не ошибка)",
     "PROGRAM P_Test\nVAR a : ARRAY[0..4] OF INT; i : INT; END_VAR\n"
     "FOR i := 0 TO 4 DO a[i] := i; END_FOR\nEND_PROGRAM\n"),
]


def compile_case(code, kind):
    """Собрать фрагмент в проекте CODESYS 4. → (ошибок или None, первые сообщения)."""
    if not os.path.exists(C4BUILD):
        return None, []
    tmp = tempfile.mkdtemp()
    old = c4_fixtures.OUT
    try:
        c4_fixtures.OUT = tmp
        m = re.match(r"\s*(PROGRAM|FUNCTION_BLOCK|FUNCTION)\s+(\w+)", code)
        kw, name = m.group(1).upper(), m.group(2)
        ext = {"PROGRAM": "prg", "FUNCTION_BLOCK": "fb", "FUNCTION": "fn"}[kw]
        # функцию вызываем, иначе компилятор её может не разбирать
        decl, call = ("", f"{name}();") if kw == "PROGRAM" else \
            (f"    rRes : REAL;\n", f"rRes := {name}(1.0);") if kw == "FUNCTION" else \
            (f"    fbInst : {name};\n", "fbInst();")
        c4_fixtures.project("ai_case", {f"{name}.{ext}.st": code,
                                        "PLC_PRG.prg.st": f"PROGRAM PLC_PRG\nVAR\n{decl}END_VAR\n{call}\nEND_PROGRAM\n"},
                            ["PLC_PRG"], watchdog=True)
        out = subprocess.run([C4BUILD, os.path.join(tmp, "ai_case.fbsdev")], capture_output=True,
                             text=True, timeout=400).stdout
    finally:
        c4_fixtures.OUT = old
        shutil.rmtree(tmp, ignore_errors=True)
    m = re.search(r"Компиляция завершена -- (\d+) ошибок", out)
    msgs = [ln.strip() for ln in out.splitlines()
            if ln.strip() and not re.search(r"\.fbsdev|^\d|Компиляция|----|типизировать|генерировать"
                                            r"|^Memory|^Code generator|^Compilation|^BootApp|^Added|^Writing", ln)]
    return (int(m.group(1)) if m else -1), msgs[:2]


def lint_case(code):
    try:
        r = mcp_server.lint_st({"code": code})
    except mcp_server.ToolError as e:
        return {"error": str(e)}
    return {"rules": sorted({f["rule"] for f in r["findings"]}),
            "high": r["summary"]["high"], "medium": r["summary"]["medium"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("-o", default=None)
    a = ap.parse_args()
    rows = []
    for cid, kind, what, code in CASES:
        errs, msgs = (None, []) if a.no_compile else compile_case(code, kind)
        lint = lint_case(code)
        rows.append({"id": cid, "kind": kind, "what": what, "compile_errors": errs,
                     "compiler": msgs, "lint": lint})
        flag = "—" if errs is None else ("ok" if errs == 0 else f"{errs} ош.")
        print(f"{cid:18} {kind:5} компилятор: {flag:7} линтер: {lint}", flush=True)
    if a.o:
        with open(a.o, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
