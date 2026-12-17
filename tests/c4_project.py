#!/usr/bin/env python3
"""
Проект CODESYS 4 прямо из папки (.fbsdev / .fbsws): читатель, LD → ST, задачи, строки.

Главные обещания, которые здесь проверяются, а не декларируются:
  1. на ST-проекте срабатывают те же классы ошибок, что на synthetic_bugs.xml, и номер
     строки у находки — строка ИСХОДНОГО файла (`Application.iecapp^/Main.prg.st:15`);
  2. LD переводится в эквивалентный ST поэлементно, и каждая строка ST стоит на строке
     JSON своего элемента: находка в LD ведёт к катушке или блоку, а не «куда-то в POU»;
  3. на чистом LD (ld_cells компилируется c4-cli без ошибок) — ни одной ложной находки
     по коду;
  4. задачи и сторожевой таймер — из TaskConfiguration.json, устройство — из Devices/;
  5. неизвестный файл или элемент LD — понятная строка «не поддержано / не разобрано»
     в отчёте, а не падение и не молчаливый пропуск.

Фикстуры — синтетика (tools/c4_fixtures.py). Образцы владельца проверяются, только если
задан PLC_LINT_C4_SAMPLES=<каталог> (в git их нет).

Запуск: .venv/bin/python tests/c4_project.py
"""
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import c4_project  # noqa: E402
import engine  # noqa: E402

# в открытом репозитории синтетика лежит в examples/
FX = next(p for p in (os.path.join(HERE, "fixtures", "c4"), os.path.join(ROOT, "examples", "c4"))
          if os.path.isdir(p))
SYNTH = next(p for p in (os.path.join(HERE, "fixtures", "synthetic_bugs.xml"),
                         os.path.join(ROOT, "examples", "synthetic_bugs.xml")) if os.path.exists(p))
ST_BUGS = os.path.join(FX, "st_bugs.fbsdev")
LD_CELLS = os.path.join(FX, "ld_cells.fbsdev")
LD_BUGS = os.path.join(FX, "ld_bugs.fbsdev")
APP = "Application.iecapp^/"

fail = 0


def check(cond, msg):
    global fail
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        fail += 1
    return cond


def where(rep):
    return {(f.rule, f.file, f.line) for f in rep.findings}


def file_line(project, rel, n):
    with open(os.path.join(project, rel), encoding="utf-8") as fh:
        return fh.read().split("\n")[n - 1]


print("1. ST: классы synthetic_bugs.xml и строки исходного файла")
rep = engine.analyze_c4(ST_BUGS)
main = APP + "Main.prg.st"
expected = {
    ("array-bounds", main, 14), ("div-by-zero", main, 15), ("int-division", main, 16),
    ("timer-zero-pt", main, 17), ("self-assignment", main, 18), ("empty-branch", main, 19),
    ("case-without-else", main, 21), ("infinite-loop", main, 25),
    ("undeclared-global", main, None), ("undeclared-variable", main, 29),
}
got = where(rep)
check(expected <= got, "находки и строки совпадают" + ("" if expected <= got
                                                      else f" — нет {sorted(expected - got, key=str)}"))
for rule, rel, line in sorted(expected, key=str):
    f = next(f for f in rep.findings if f.rule == rule and f.line == line)
    if line and f.code:
        check(f.code.strip() in file_line(ST_BUGS, rel, line),
              f"{rule}: строка {line} файла — та, что в находке")
synth = engine.analyze(SYNTH)
st_classes = {"array-bounds", "div-by-zero", "int-division", "timer-zero-pt", "self-assignment",
              "empty-branch", "case-without-else", "infinite-loop", "undeclared-global"}
check(st_classes <= {f.rule for f in synth.findings}, "эти классы есть и в synthetic_bugs.xml")
check(not any(f.rule == "undeclared-variable" and f.detail.split("`")[1].lower().startswith("gvl.")
              for f in rep.findings), "gvl.* не дублируется правилом undeclared-variable")
check(rep.pou_count == 3 and rep.name == "st_bugs", "3 POU, имя проекта по папке")

print("1a. GVL в NAMESPACE, метод и действие ФБ, интерфейс, структура")
meth = APP + "FB_Helper.fb.st^/Scale.meth.st"
check(("undeclared-variable", meth, 6) in got,
      "необъявленная в методе: файл и строка метода, имена ФБ-владельца видны (iIn не находка)")
check(("undeclared-variable", main, 31) in got and any("GVL_Plant.pLevl" in f.detail for f in rep.findings),
      "опечатка в поле GVL из пространства имён: GVL_Plant.pLevl")
check(not any("gLevel" in f.detail for f in rep.findings), "gvl.gLevel объявлен — не находка")
check(rep.globals_count == 3, f"глобалы из двух GVL: {rep.globals_count}")
check(not rep.notes, f"GVL, метод и свойство не попадают в «не поддержано» ({rep.notes})")
prop = APP + "FB_Helper.fb.st^/Gain.prop.st"
check(("undeclared-variable", prop, 6) in got and any("kGone" in f.detail for f in rep.findings),
      "необъявленная в аксессоре SET: файл свойства и строка в нём")
check(not any(f.rule == "undeclared-variable" and f.file == prop and f.line == 2 for f in rep.findings),
      "имя свойства внутри аксессора (Gain := …) объявлено — не находка")
clean = engine.analyze_c4(os.path.join(FX, "st_clean.fbsdev"))
noisy = [(f.rule, f.file, f.line) for f in clean.findings if f.file]
check(not noisy and not clean.notes,
      f"чистый проект (компилируется c4-cli): ни находок по коду, ни «не поддержано» ({noisy}, {clean.notes})")
cp = c4_project.read(os.path.join(FX, "st_clean.fbsdev"))
check(sorted(s.name for s in cp.subs) == ["Clear", "Gain__get", "Gain__set", "Scale"]
      and all(s.parent.name == "FB_Scaler" for s in cp.subs),
      "метод, действие и аксессоры свойства привязаны к ФБ по папке FB_Scaler.fb.st^/")
check("U_Word" in cp.types and cp.structs.get("U_Word") == [("w", "WORD"), ("b", "ARRAY[0..1] OF BYTE")]
      and "T_Percent" in cp.types, "union с полями и alias прочитаны")
check("I_Scaler" in cp.interfaces and cp.structs.get("ST_Pump") == [("iSpeed", "INT"), ("wState", "WORD")],
      "интерфейс и поля структуры прочитаны")
xml = ET.tostring(c4_project.to_plcopen(cp), encoding="unicode")
check('<ns0:method name="Scale"' in xml and '<ns0:action name="Clear"' in xml and 'name="ST_Pump"' in xml,
      "в дереве PLCopen: method, action и dataType структуры")

check(not any(f.rule == "missing-implicit-checks" for f in rep.findings + clean.findings),
      "«нет функций неявного контроля» на CODESYS 4 не выдаётся: добавить их там нельзя")

print("2. задачи и устройство из JSON")
check(os.path.exists(os.path.join(ST_BUGS, APP + "main.json"))
      and not os.path.exists(os.path.join(ST_BUGS, APP + "TaskConfiguration.json")),
      "в st_bugs конфигурация задач под другим именем (main.json)")
check(not any(f.rule == "watchdog-disabled" for f in rep.findings),
      "watchdogEnable: false читается, а неподдерживаемый watchdog не выдаёт находку")
check(not rep.notes, f"распознанные JSON не попадают в «не поддержано» ({rep.notes})")
dead = {f.pou for f in rep.findings if f.rule == "dead-pou"}
check(dead == {"FB_Helper"}, f"dead-pou только FB_Helper: PLC_PRG зовёт задача, Main зовёт PLC_PRG ({dead})")
t = rep.device["tasks"]
check(t == [{"name": "MainTask", "interval_ms": 20.0, "priority": "1", "watchdog": False}],
      f"задача: имя, цикл 20 мс (interval в мкс), приоритет ({t})")
check(rep.device.get("controller_label") == "CODESYS_Control_for_Linux_SL 4.22.0.0",
      "контроллер из Devices/DeviceTree.json")
cells = engine.analyze_c4(LD_CELLS)
check(cells.device["tasks"][0]["watchdog"],
      "watchdogEnable: true сохраняется в данных задачи")

print("2a. Делитель из GVL")
with tempfile.TemporaryDirectory() as tmp:
    project = Path(tmp) / "Globals.fbsdev"
    app = project / APP
    app.mkdir(parents=True)
    source = app / "Read.prg.st"
    assignment = "rResult := 10 / Measurements . rDivisor;"
    source.write_text(f"PROGRAM Read\nVAR\nrResult : REAL;\nEND_VAR\n{assignment}\nEND_PROGRAM\n")
    gvl = app / "Measurements.gvl"
    declaration = ("{{attribute 'qualified_only'}}\nNAMESPACE Measurements\nVAR_GLOBAL\n"
                   "rDivisor : REAL{init};\nEND_VAR\nEND_NAMESPACE\n")
    gvl.write_text(declaration.format(init=""))
    findings = engine.analyze_c4(str(project), lang="en").findings
    check(any(f.rule == "div-by-zero" and f.severity == "medium" and f.file == APP + "Read.prg.st"
              and f.line == 5 for f in findings), "глобальный делитель по умолчанию равен 0, строка 5")

    gvl.write_text(declaration.format(init=" := 2.0"))
    check(not any(f.rule == "div-by-zero" for f in engine.analyze_c4(str(project)).findings),
          "ненулевой инициализатор не создаёт находку")
    gvl.write_text(declaration.format(init=""))
    writer = app / "Write.prg.st"
    writer.write_text("PROGRAM Write\nVAR\nEND_VAR\nMeasurements.rDivisor := 2;\nEND_PROGRAM\n")
    check(not any(f.rule == "div-by-zero" for f in engine.analyze_c4(str(project)).findings),
          "запись в другом POU учитывается")
    writer.unlink()
    source.write_text(source.read_text().replace(assignment,
                      f"IF Measurements.rDivisor <> 0.0 THEN\n{assignment}\nEND_IF"))
    check(not any(f.rule == "div-by-zero" for f in engine.analyze_c4(str(project)).findings),
          "защита от нуля учитывается")

print("3. LD → ST поэлементно, строка ST = строка JSON элемента")
proj = c4_project.read(LD_CELLS)
ld = next(p for p in proj.pous if p.lang == "ld")
lines = {i: s for i, s in enumerate(ld.body.split("\n"), 1) if s.strip()}
st = [s.strip() for s in lines.values()]
expect_st = [
    "(* Пуск: последовательно, нормально замкнутый *)",
    "bRun := bStart AND NOT bStop;",                     # последовательно + НЗ контакт
    "bLamp := (bStart OR bAux) AND NOT bAlarm;",         # закрытая параллель = ИЛИ
    "bHorn := NOT bRun;",                                # инверсная катушка
    "IF bAlarm THEN bLatch := TRUE; END_IF;",            # set
    "IF bStop THEN bLatch := FALSE; END_IF;",            # reset
    "bEdge := LD_RISING(bStart);",                       # передний фронт
    "bFall := LD_FALLING(bStop);",                       # задний фронт
    "bOut1 := bRun;",                                    # открытая параллель: ветвь 1
    "bOut2 := bRun AND bAux;",                           # открытая параллель: ветвь 2
    "tDelay(IN := bRun, PT := T#5S);",                   # ФБ: поток на IN, InVariable на PT
    "tElapsed := tDelay.ET;",                            # выход ФБ в OutVariable
    "bOut3 := tDelay.Q;",                                # главный выход несёт поток дальше
    "IF bRun THEN", "iSum := iA + iB;", "END_IF;",       # оператор с EN
    "bOut4 := bRun;",                                    # ENO несёт поток EN
    "bGt := iSum > 100;",                                # сравнение без EN
    "IF bAlarm THEN JMP skip; END_IF;",                  # переход
    "skip:",                                             # метка сети
    "IF bStop THEN RETURN; END_IF;",                     # возврат
    "(* сумма двух входов *) iSum := iA + iB;",          # ST-блок: код как есть, // → (* *)
    "bOut1 := bRun;",                                    # поток через ST-блок без изменений
]
check(st == expect_st, "перевод совпадает с ожидаемым" + ("" if st == expect_st else
                                                          f"\n      получено: {st}"))
for n, s in lines.items():
    s = s.strip()
    src = file_line(LD_CELLS, ld.rel, n)
    kind = ("StructuredTextBlock" if s.startswith("(* сумма") else
            "Coil" if ":=" in s and not s.startswith(("IF", "tDelay(", "tElapsed", "iSum"))
            else None)
    if kind and "bLatch" not in s:
        check(f'"{kind}"' in src, f"строка {n} `{s}` стоит на элементе {kind} в JSON")
check('"Jump"' in file_line(LD_CELLS, ld.rel, next(n for n, s in lines.items() if "JMP" in s)),
      "переход стоит на элементе Jump")
check('"Block"' in file_line(LD_CELLS, ld.rel, next(n for n, s in lines.items() if s.startswith("tDelay("))),
      "вызов ФБ стоит на элементе Block")
code = [f for f in cells.findings if f.file]
check(not code, "чистый LD без ложных находок по коду" + ("" if not code else f": {[(f.rule, f.line) for f in code]}"))
check(not cells.notes, "в чистом LD всё разобрано")

print("4. LD с засеянными ошибками")
bugs = engine.analyze_c4(LD_BUGS)
bl = APP + "bugs.prg.ld"
want = {"timer-zero-pt", "div-by-zero", "self-assignment", "undeclared-variable"}
by = {f.rule: f for f in bugs.findings if f.file == bl and "kGone" not in f.detail}
check(want <= set(by), f"найдены {sorted(want)}" + ("" if want <= set(by) else f" — есть только {sorted(by)}"))
for rule, elem in (("timer-zero-pt", "Block"), ("div-by-zero", "Block"),
                   ("self-assignment", "Coil"), ("undeclared-variable", "Coil")):
    if rule in by:
        check(f'"{elem}"' in file_line(LD_BUGS, bl, by[rule].line),
              f"{rule}: строка {by[rule].line} — элемент {elem} в JSON")
check("bMissing" in by.get("undeclared-variable", engine.Finding("", "", "", "")).detail,
      "необъявленная переменная LD названа")
kg = next((f for f in bugs.findings if f.rule == "undeclared-variable" and "kGone" in f.detail), None)
check(kg is not None and '"StructuredTextBlock"' in file_line(LD_BUGS, bl, kg.line),
      "необъявленная в ST-блоке цепи LD: строка — элемент StructuredTextBlock в JSON")
check(any("FutureElement" in n and "не разобран" in n for n in bugs.notes),
      f"неизвестный элемент LD — строка «не разобран» в отчёте ({bugs.notes})")
en = engine.analyze_c4(LD_BUGS, lang="en")
check(any("FutureElement" in n and "not translated" in n for n in en.notes), "то же по-английски")

print("5. неподдержанные файлы: понятная строка, не падение и не пропуск")
tmp = tempfile.mkdtemp()
try:
    p = shutil.copytree(ST_BUGS, os.path.join(tmp, "extra.fbsdev"))
    app = os.path.join(p, "Application.iecapp^")
    for name, text in (("Chart.sfc", "что-то из будущих версий\n"),
                       ("E_Mode.enum", "TYPE E_Mode :\n(\n    Off := 0,\n    On := 1\n);\nEND_TYPE\n"),
                       ("Orphan.meth.st", "METHOD Orphan : INT\nOrphan := 1;\nEND_METHOD\n"),
                       ("FB_Helper.fb.st^/Level.prop.st", "PROPERTY Level : INT\n"),
                       ("Broken.prg.ld", "PROGRAM Broken\nVAR\nEND_VAR\n__BEGIN_IMPLEMENTATION('LD')\n{oops\n")):
        with open(os.path.join(app, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(os.path.join(app, "Unknown.json"), "w", encoding="utf-8") as fh:
        fh.write('{"something": 1}')
    q = shutil.copytree(ST_BUGS, os.path.join(tmp, "json_only.fbsdev"))
    with open(os.path.join(q, "Application.iecapp^", "Unknown.json"), "w", encoding="utf-8") as fh:
        fh.write('{"something": 1}')
    rq = engine.analyze_c4(q)
    check(any("Unknown.json: JSON-объект этого вида не поддержан" in n for n in rq.notes),
          "неизвестный JSON — «не поддержано»")
    check(any(f.rule == "undeclared-variable" for f in rq.findings)
          and not any("пропущена" in n for n in rq.notes),
          "неизвестный JSON имён не объявляет — undeclared-variable работает")
    r = engine.analyze_c4(p)
    notes = "\n".join(r.notes)
    for frag in ("Chart.sfc: объект этого вида не поддержан", "Broken.prg.ld: файл не разобран",
                 "Level.prop.st: файл не разобран: нет PROPERTY_GET", "Orphan.meth.st: ",
                 "проверка необъявленных переменных пропущена"):
        check(frag in notes, f"в отчёте: «{frag}…»")
    check("E_Mode.enum" not in notes, "перечисление читается, в «не поддержано» его нет")
    check(not any(f.rule == "undeclared-variable" for f in r.findings),
          "при непрочитанном объекте неизвестного вида проверка необъявленных переменных молчит")
    check(any(f.rule == "undeclared-global" for f in r.findings),
          "GVL прочитан, поэтому gvl.missing по-прежнему ловится")
    check(r.pou_count == 3, "битый файл не роняет разбор остальных POU")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("6. поиск проектов: папка, рабочая область, каталог")
found = sorted(os.path.basename(x) for x in c4_project.find_projects(FX))
check(found == ["MathKit.fbslib", "PumpKit.fbslib", "itp_bugs.fbsdev", "itp_clean.fbsdev", "ld_bugs.fbsdev", "ld_cells.fbsdev", "st_bugs.fbsdev", "st_clean.fbsdev"], f"каталог → {found}")
ws = c4_project.find_projects(os.path.join(FX, "plant.fbsws"))
check([os.path.basename(x) for x in ws] == ["st_bugs.fbsdev"], ".fbsws → проекты из JSON")
check(c4_project.find_projects(ST_BUGS + "/") == [ST_BUGS], "папка .fbsdev (и со слешем)")
check(c4_project.inside_project(os.path.join(ST_BUGS, "Devices", "x", "device.devdesc.xml")),
      "XML внутри проекта распознаётся как часть проекта")

print("7. JSON со строками")
obj = c4_project.json_with_lines('{\n  "a": [\n    {"$type": "X"},\n    {\n      "b": 1.5e1\n    }\n  ]\n}', 10)
check(obj.line == 11 and obj["a"][0].line == 12 and obj["a"][1].line == 14
      and obj["a"][1]["b"] == 15.0, "строки объектов и числа как у json.loads")

samples = os.environ.get("PLC_LINT_C4_SAMPLES")
if samples:
    print("8. образцы владельца (PLC_LINT_C4_SAMPLES)")
    projs = c4_project.find_projects(samples)
    check(projs, f"проекты найдены: {len(projs)}")
    ld_undeclared = 0
    for d in projs:
        r = engine.analyze_c4(d)
        ld_undeclared += sum(1 for f in r.findings
                             if f.rule == "undeclared-variable" and f.file.endswith(".ld"))
        check(True, f"{os.path.basename(d)}: без падения, {len(r.findings)} находок, заметок {len(r.notes)}")
    check(ld_undeclared > 0, f"необъявленные переменные в LD видны ({ld_undeclared})")
    for d in projs:
        r = engine.analyze_c4(d)
        check(not r.notes, f"{os.path.basename(d)}: «не поддержано» нет ({r.notes})")
        check(not any("пропущена" in n for n in r.notes),
              f"{os.path.basename(d)}: проверка необъявленных не пропущена ({r.notes})")
        if r.device.get("tasks"):
            check(any(t["watchdog"] is not None for t in r.device["tasks"]),
                  f"{os.path.basename(d)}: задачи прочитаны ({[t['name'] for t in r.device['tasks']]})")

print()
print("ИТОГ:", "ok" if not fail else f"{fail} FAIL")
sys.exit(1 if fail else 0)
