#!/usr/bin/env python3
"""
Локальная версия: тот же отчёт, что в вебе, и ни одного обращения к сети.

Главное обещание CLI — «файл не покидает компьютер». Оно продаёт продукт там, где
веб-версию не пустит политика заказчика, поэтому проверяется не глазами, а запретом:
socket подменяется на взрывающийся, и весь прогон идёт под ним. Любой сетевой вызов —
телеметрия, проверка обновлений, шрифт в отчёте — уронит тест, а не всплывёт у
инженера в корпоративном файрволе.

Второе: находки CLI и сайта должны совпадать. Разъехавшись, они превратят «тот же
движок» в неправду, а два набора правил — в два разных продукта.
"""
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# В публичном репозитории та же фикстура лежит в examples/ рядом с разбором находок —
# ищем в обоих местах, чтобы файл работал без правок в любом из двух репозиториев.
FIXTURE = next(p for p in (os.path.join(HERE, "fixtures", "synthetic_bugs.xml"),
                           os.path.join(ROOT, "examples", "synthetic_bugs.xml"))
               if os.path.exists(p))
sys.path.insert(0, ROOT)

fail = 0


def check(cond, msg):
    global fail
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        fail += 1
    return cond


print("1. прогон под запретом сети")


class _NoNetwork(socket.socket):
    def __init__(self, *a, **kw):
        raise AssertionError("CLI попытался открыть сокет — обещание «файл никуда не уходит» нарушено")


_real_socket, _real_create = socket.socket, socket.create_connection
socket.socket = _NoNetwork
socket.create_connection = lambda *a, **kw: (_ for _ in ()).throw(
    AssertionError("CLI попытался установить соединение"))
try:
    import cli  # импорт тоже под запретом: модуль не должен ничего дёргать на старте

    with open(FIXTURE, "rb") as fh:
        data = fh.read()
    out = io.StringIO()
    _stdout, sys.stdout = sys.stdout, out
    try:
        with tempfile.TemporaryDirectory() as tmp:
            xml = os.path.join(tmp, "client_project.xml")
            with open(xml, "wb") as fh:
                fh.write(data)
            code = cli.main([xml, "--lang", "ru", "--no-color"])
            html_path = os.path.join(tmp, "client_project-report.html")
            html_exists = os.path.exists(html_path)
            html_text = open(html_path, encoding="utf-8").read() if html_exists else ""
    finally:
        sys.stdout = _stdout
    check(True, "прогон завершился, сеть не тронута")
except AssertionError as e:
    check(False, str(e))
finally:
    socket.socket, socket.create_connection = _real_socket, _real_create

console = out.getvalue()
check(code == 0, f"код возврата без --fail-on: {code}")
check(html_exists, "HTML-отчёт сохранён рядом с файлом")

print("2. отчёт автономен — открывается без интернета")
for bad in ("http://", "https://cdn", "//fonts", "src=\"http"):
    check(bad not in html_text.replace('href="https://plc-linter', ""),
          f"нет внешней загрузки: {bad!r}")
check("<style>" in html_text, "стили встроены в файл")

print("3. находки совпадают с движком сайта")
import engine  # noqa: E402

report = engine.analyze(data, lang="ru")
check(f"{engine.quality_score(report)}" in html_text, "оценка в отчёте та же, что у движка")
for f in report.findings[:6]:
    check(f.title in html_text, f"находка в отчёте: {f.title[:44]}")

print("4. машинный вывод для CI")
res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), FIXTURE, "--json", "--no-html"],
                     capture_output=True, text=True, timeout=120)
check(res.returncode == 0, f"код возврата: {res.returncode}")
try:
    payload = json.loads(res.stdout)
    check(isinstance(payload, list) and payload, "JSON разобран")
    item = payload[0]
    check(item["summary"]["high"] == report.summary["high"],
          f"высоких находок столько же: {item['summary']['high']}")
    # в машинный вывод не должен просачиваться код клиента — только имена и места
    check(all("code" not in f for f in item["findings"]), "в JSON нет исходных строк кода")
except json.JSONDecodeError as e:
    check(False, f"JSON не разобран: {e}")

print("5. --fail-on для сборочной линии")
res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), FIXTURE,
                      "--fail-on", "high", "--no-html", "-q"], capture_output=True, text=True, timeout=120)
check(res.returncode == 1, f"есть высокие → код 1 (получено {res.returncode})")

print("6. посторонний XML не выдаётся за проект")
with tempfile.TemporaryDirectory() as tmp:
    junk = os.path.join(tmp, "notes.xml")
    with open(junk, "w", encoding="utf-8") as fh:
        fh.write("<?xml version='1.0'?><svg><rect/></svg>")
    res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), junk, "--no-html"],
                         capture_output=True, text=True, timeout=120)
    check(res.returncode == 2, f"код ошибки 2 (получено {res.returncode})")
    check("PLCopenXML" in res.stderr, "сказано, что это не экспорт PLCopenXML")

print("7. --json не трогает каталог входа")
# Прогон «только чтение» в CI или на чужом проекте не должен оставлять следов:
# раньше рядом с входом появлялся *-report.html, хотя HTML никто не просил.
with tempfile.TemporaryDirectory() as tmp:
    xml = os.path.join(tmp, "client_project.xml")
    with open(xml, "wb") as fh:
        fh.write(data)
    before = sorted(os.listdir(tmp))
    res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), xml, "--json"],
                         capture_output=True, text=True, timeout=120)
    check(res.returncode == 0, f"код возврата: {res.returncode}")
    check(sorted(os.listdir(tmp)) == before,
          f"каталог входа не изменился: {sorted(os.listdir(tmp))}")
    # явная просьба — HTML рядом с файлом, как ждёт GitHub Action при html: true
    res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), xml, "--json", "--html"],
                         capture_output=True, text=True, timeout=120)
    check(os.path.exists(os.path.join(tmp, "client_project-report.html")),
          "--json --html: HTML рядом с файлом")
    check(json.loads(res.stdout)[0]["summary"]["high"] == report.summary["high"],
          "--json --html: JSON в stdout не испорчен")
    os.remove(os.path.join(tmp, "client_project-report.html"))
    # файл сразу после --html не должен стать путём отчёта (иначе вход затёрт)
    res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), "--html", xml, "--no-color"],
                         capture_output=True, text=True, timeout=120)
    check(open(xml, "rb").read() == data, "--html перед файлом: вход не перезаписан")
    check(os.path.exists(os.path.join(tmp, "client_project-report.html")),
          "--html перед файлом: HTML рядом с файлом")

print("8. справка на двух языках")
for lg, word in (("ru", "файлов не пишет"), ("en", "writes no files")):
    res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), "--help", "--lang", lg],
                         capture_output=True, text=True, timeout=120)
    check(word in res.stdout, f"--help --lang {lg}: про --json сказано, что файлов нет")

print("9. проект CODESYS 4 прямо из папки: файл и строка исходника")
C4 = next((p for p in (os.path.join(HERE, "fixtures", "c4"), os.path.join(ROOT, "examples", "c4"))
           if os.path.isdir(p)), None)
if check(C4 is not None, "синтетика CODESYS 4 на месте"):
    socket.socket = _NoNetwork
    try:
        out2 = io.StringIO()
        _stdout, sys.stdout = sys.stdout, out2
        try:
            code = cli.main([os.path.join(C4, "ld_bugs.fbsdev"), "--json", "--lang", "ru"])
        finally:
            sys.stdout = _stdout
        check(True, ".fbsdev разобран под запретом сети")
    except AssertionError as e:
        check(False, str(e))
        code = None
    finally:
        socket.socket = _real_socket
    try:
        item = json.loads(out2.getvalue())[0]
        src = [f for f in item["findings"] if f.get("source")]
        check(item["file"] == "ld_bugs.fbsdev" and src, "у находок есть исходный файл (source)")
        f0 = next((f for f in src if f["rule"] == "div-by-zero"), None)
        if check(f0 is not None, "деление на ноль в LD найдено"):
            path = f0["source"] if os.path.isabs(f0["source"]) else os.path.join(os.getcwd(), f0["source"])
            line = open(path, encoding="utf-8").read().split("\n")[f0["line"] - 1]
            check('"Block"' in line, f"source:line ведёт на блок DIV в JSON ({f0['source']}:{f0['line']})")
        check(any("FutureElement" in n for n in item.get("notes", [])), "неразобранный элемент LD — в notes")
    except (json.JSONDecodeError, IndexError, KeyError) as e:
        check(False, f"JSON по проекту CODESYS 4 не разобран: {e}")
    res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), C4, "--json"],
                         capture_output=True, text=True, timeout=120)
    names = sorted(r["file"] for r in json.loads(res.stdout or "[]"))
    check(names == ["MathKit.fbslib", "PumpKit.fbslib", "itp_bugs.fbsdev", "itp_clean.fbsdev",
                    "ld_bugs.fbsdev", "ld_cells.fbsdev", "st_bugs.fbsdev", "st_clean.fbsdev"],
          f"каталог: проекты .fbsdev найдены, XML внутри них не тронут ({names})")
    res = subprocess.run([sys.executable, os.path.join(ROOT, "cli.py"), os.path.join(C4, "plant.fbsws"),
                          "--json"], capture_output=True, text=True, timeout=120)
    check([r["file"] for r in json.loads(res.stdout or "[]")] == ["st_bugs.fbsdev"],
          "рабочая область .fbsws → её проекты")

    print("10. --watch: один отчёт после сохранения")
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / "Watch.fbsdev"
        shutil.copytree(Path(C4) / "st_clean.fbsdev", project)
        source = project / "Application.iecapp^" / "PLC_PRG.prg.st"
        original = source.read_text(encoding="utf-8")
        report_path = project / "watch.html"
        output = io.StringIO()
        tick = 0
        first_report = ""

        def watch_tick(_delay):
            global tick, first_report
            tick += 1
            if tick == 3:
                if report_path.is_file():
                    first_report = report_path.read_text(encoding="utf-8")
                source.write_text("", encoding="utf-8")
            elif tick == 4:
                source.write_text(original.replace("iRes := fbScale.Scale(iFactor := 3);",
                                                   "iRes := 1 / 0;"), encoding="utf-8")
            elif tick == 7:
                cache = project / ".intermediate"
                cache.mkdir()
                (cache / "compiler.log").write_text("cache", encoding="utf-8")
            elif tick == 11:
                raise KeyboardInterrupt

        with patch.object(cli.time, "sleep", watch_tick), \
                patch.object(cli.time, "monotonic", lambda: tick / 2), \
                patch.object(cli.sys, "stdout", output):
            code = cli.main([str(project), "--watch", "--html", str(report_path),
                             "--lang", "en", "--fail-on", "high"])
        check(first_report and "1 / 0" not in first_report, "первичный отчёт создан до изменений")
        check(output.getvalue().count("Local check") == 2,
              "одна повторная проверка, отчёт и кэш её не запускают")
        check(code == 1 and "1 / 0" in report_path.read_text(encoding="utf-8"),
              "обновлённый отчёт содержит новую находку")

    print("11. --baseline: старые замечания не блокируют проверку")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        accepted = root / "Accepted.fbslib"
        current = root / "Current.fbslib"
        method = Path("FB_Pump.fb.st^/Stop.meth.st")
        for library in (accepted, current):
            shutil.copytree(Path(C4) / "PumpKit.fbslib", library)
        accepted_code = ("METHOD PUBLIC Stop\nVAR\n    iValue : INT;\nEND_VAR\n"
                         "iValue := 1 / 0;\nbRunning := FALSE;\nEND_METHOD\n")
        (accepted / method).write_text(accepted_code, encoding="utf-8")
        shifted_code = accepted_code.replace("iValue := 1", "\niValue := 1")
        (current / method).write_text(shifted_code, encoding="utf-8")
        command = [sys.executable, os.path.join(ROOT, "cli.py"), str(current),
                   "--baseline", str(accepted), "--fail-on", "high", "--lang", "en"]
        res = subprocess.run(command, capture_output=True, text=True, timeout=30)
        html_path = root / "Current-new-findings.html"
        check(res.returncode == 0 and "No new findings." in res.stdout,
              "перенос строки не превращает старую находку в новую")
        check(html_path.exists() and "No new findings." in html_path.read_text(encoding="utf-8"),
              "HTML сравнения сохраняется отдельно")
        new_code = shifted_code.replace("bRunning :=", "iValue := 2 / 0;\nbRunning :=")
        (current / method).write_text(new_code, encoding="utf-8")
        res = subprocess.run(command + ["--json"], capture_output=True, text=True, timeout=30)
        payload = json.loads(res.stdout)[0]
        check(res.returncode == 1 and payload["summary"]["high"] == 1,
              "новая находка того же правила в том же методе блокирует проверку")
        check(payload["baseline"] == accepted.name and payload["findings"][0]["line"] == 7,
              "JSON показывает принятую версию и строку новой находки")

print()
print("CLI LOCAL OK" if not fail else f"CLI LOCAL: {fail} провал(ов)")
sys.exit(1 if fail else 0)
