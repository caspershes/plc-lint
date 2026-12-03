#!/usr/bin/env python3
"""
.export, где тексты программ лежат одним куском (TextBlobForSerialisation — CODESYS 3.5.10 и
среды на нём, Weintek), и защита от «пустого» отчёта.

Повод (03.12.2026, независимый замер на чужой котельной): такой экспорт читался как проект без
единого POU, и пользователь получал «96 из 100» и «сигнала нет» по всем защитам — молча.

  1. тот же проект с текстами одним куском даёт те же находки, что построчный (TextLines);
  2. тексты программ в файле есть, а не прочитано ни одного POU — ошибка NoProgramError,
     а не отчёт; так же PLCopen XML без POU;
  3. CLI и MCP говорят об этом человеческими словами и не выдают оценку.

Запуск: .venv/bin/python tests/export_blob.py
"""
import io
import os
import re
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import engine  # noqa: E402
import mcp_server  # noqa: E402

FX = next(p for p in (os.path.join(HERE, "fixtures"), os.path.join(ROOT, "examples")) if os.path.isdir(p))
LINES = open(os.path.join(FX, "export_bugs.export"), encoding="utf-8").read()
SYNTH = open(os.path.join(FX, "synthetic_bugs.xml"), encoding="utf-8").read()

fail = 0


def check(cond, msg):
    global fail
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        fail += 1


def to_blob(text):
    """TextLines → TextDocument/TextBlobForSerialisation с тем же текстом."""
    def one(m):
        rows = re.findall(r'<Single Name="Text">(.*?)</Single>', m.group(0), re.S)
        joined = "\r\n".join(rows)          # в настоящих файлах переводы строк CRLF
        return ('<Single Name="TextDocument" Type="{f3878285-8e4f-490b-bb1b-9acbb7eb04db}" '
                'Method="IArchivable"><Single Name="TextBlobForSerialisation" Type="string">'
                + joined + "</Single></Single>")
    return re.sub(r'<Array Name="TextLines">.*?</Array>', one, text, flags=re.S)


def keyset(rep):
    return sorted((f.rule, f.pou, f.line) for f in rep.findings)


print("1. текст одним куском читается так же, как построчный")
BLOB = to_blob(LINES)
check("TextLines" not in BLOB and BLOB.count("TextBlobForSerialisation") == LINES.count('<Array Name="TextLines">'),
      "все разделы переведены в TextBlobForSerialisation")
a = engine.analyze_export(io.BytesIO(LINES.encode()))
b = engine.analyze_export(io.BytesIO(BLOB.encode()))
check(a.pou_count == b.pou_count > 0, f"POU: построчно {a.pou_count}, куском {b.pou_count}")
check(keyset(a) == keyset(b), "находки и строки совпадают"
      + ("" if keyset(a) == keyset(b) else f": {set(keyset(a)) ^ set(keyset(b))}"))

print("2. программы есть, а не прочитано ни одной — ошибка, а не отчёт")
UNREAD = BLOB.replace("TextBlobForSerialisation", "TextBlobFromTheFuture")
try:
    engine.analyze_export(io.BytesIO(UNREAD.encode()))
    check(False, ".export с непонятным видом текста — NoProgramError")
except engine.NoProgramError:
    check(True, ".export с непонятным видом текста — NoProgramError")
# прочитан хоть один текст (здесь — список глобалов), программ нет: законный вход (так выглядит
# выгрузка одних экранов) — отчёт, а не ошибка
parts = LINES.split('<Array Name="TextLines">')
PARTIAL = parts[0] + '<Array Name="TextLines">' + parts[1] + "".join(
    '<Array Name="TextLinesFromTheFuture">' + p for p in parts[2:])
try:
    rp = engine.analyze_export(io.BytesIO(PARTIAL.encode()))
    check(rp.pou_count == 0, "прочитан только GVL, программ нет — отчёт, не ошибка (выгрузка экранов)")
except engine.NoProgramError:
    check(False, "прочитан только GVL, программ нет — отчёт, не ошибка (выгрузка экранов)")
NOPOU = re.sub(r"<pous>.*?</pous>", "<pous/>", SYNTH, flags=re.S)
try:
    engine.analyze(NOPOU.encode())
    check(False, "PLCopen XML без POU — NoProgramError")
except engine.NoProgramError:
    check(True, "PLCopen XML без POU — NoProgramError")
check(issubclass(engine.NoProgramError, engine.NotPlcOpenError),
      "наследует NotPlcOpenError: старые места обработки ошибок её тоже ловят")

print("3. CLI и MCP")
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "unread.export")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(UNREAD)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), path, "--no-html"],
                       capture_output=True, text=True, timeout=120)
    check(r.returncode != 0 and "ни одной программы" in r.stderr and "/100" not in r.stdout,
          f"CLI: ненулевой код, понятное сообщение, без оценки (код {r.returncode})")
    try:
        mcp_server.lint_file({"path": path})
        check(False, "MCP lint_file — ошибка инструмента")
    except mcp_server.ToolError as e:
        check("not a single program" in str(e) and "clean" in str(e),
              "MCP lint_file: ошибка с просьбой не считать проект чистым")

print("4. сайт (только в закрытой части: app.py в открытый репозиторий не идёт)")
try:
    os.environ.setdefault("PLC_LINT_DEMO", "1")
    import app as site  # noqa: E402
except ImportError:
    site = None
    print("  пропуск: в этой копии нет сайта")
if site:
    site.app.testing = True
    for host, text in (("plc-linter.ru", "ни одной программы"), ("plc-linter.com", "not a single program")):
        c = site.app.test_client()
        page = c.get("/", base_url=f"https://{host}").get_data(as_text=True)
        tok = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
        r = c.post("/analyze", data={"plcopen": (io.BytesIO(NOPOU.encode()), "n.xml"), "csrf": tok},
                   content_type="multipart/form-data", base_url=f"https://{host}")
        check(r.status_code == 400 and text in r.get_data(as_text=True), f"{host}: загрузка без POU — сообщение, не отчёт")

print()
print("EXPORT BLOB OK" if not fail else f"EXPORT BLOB: {fail} провал(ов)")
sys.exit(1 if fail else 0)
