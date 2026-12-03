#!/usr/bin/env python3
"""Синтетические проекты CODESYS 4 для tests/c4_project.py (tests/fixtures/c4/).

Имена свои, без объектов заказчика. Формат — как у живого CODESYS 4 1.1.0.0: проверено
компиляцией (`c4-cli bootapp compile`) копий с кэшем библиотек; сами кэши в git не кладутся.

  st_bugs.fbsdev   — ST с теми же классами ошибок, что synthetic_bugs.xml (номера строк
                     находок известны заранее), задача без сторожевого таймера; конфигурация
                     задач лежит в main.json, а не в TaskConfiguration.json
  ld_cells.fbsdev  — по сети LD на каждый элемент модели; собирается компилятором без ошибок
  ld_bugs.fbsdev   — LD с засеянными ошибками: PT := T#0S, деление на 0, присваивание самой
                     себе, необъявленная переменная (в контакте и в ST-блоке), неизвестный
                     элемент модели
  st_clean.fbsdev  — чистый ST: GVL в NAMESPACE, метод, действие и свойство ФБ
                     (`FB.fb.st^/`), интерфейс, структура, union, alias; компилируется,
                     находок по коду нет
  plant.fbsws      — рабочая область, ссылается на st_bugs.fbsdev

Запуск: .venv/bin/python tools/c4_fixtures.py
"""
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "fixtures", "c4")
DEVICE = "CODESYS_Control_for_Linux_SL"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def jdump(obj):
    return json.dumps(obj, indent="\t", ensure_ascii=False) + "\n"


def project(name, pous, tasks, watchdog=False, tasks_file="TaskConfiguration.json", interval=20000):
    base = os.path.join(OUT, name + ".fbsdev")
    shutil.rmtree(base, ignore_errors=True)
    app = os.path.join(base, "Application.iecapp^")
    write(os.path.join(base, "ProjectInfo.json"),
          jdump({"title": name, "version": "1.0.0", "company": "", "author": ""}))
    write(os.path.join(base, "Communication.settings.json"),
          jdump({"gateway": None, "device": {"nodeName": None}}))
    write(os.path.join(base, "Application.iecapp"), "{}\n")
    ident = {"type": 4102, "id": "0000 0005", "version": "4.22.0.0"}
    write(os.path.join(base, "Devices", "DeviceTree.json"),
          jdump({"deviceName": DEVICE, "identification": ident, "children": []}))
    write(os.path.join(base, "Devices", DEVICE + ".device.json"),
          jdump({"deviceDescription": {"identification": ident}, "extensions": {
              "BaseDevice.PlcConfig": {"configuration": {
                  "applicationForIoHandling": "Application", "updateIosInStop": False,
                  "stopResetBehaviour": "KeepCurrentValues", "generateForceVariables": False,
                  "showIoWarningsAsErrors": False, "deviceDiagnosis": False,
                  "symbolicIoAccess": False, "busCycleTask": "MainTask"}}}}))
    write(os.path.join(app, "Libraries.json"), jdump({
        "references": {"Standard": {"$type": "Placeholder", "placeholder": "Standard"}},
        "placeholderOverrides": {}}))
    write(os.path.join(app, tasks_file), jdump({
        "taskGroups": [{"groupName": "IEC-Tasks", "tasks": {
            "MainTask": {"calls": tasks, "priority": 1, "type": "Cyclic", "interval": interval,
                         "watchdogEnable": watchdog, "watchdogTime": 100000 if watchdog else 0,
                         "watchdogSensitivity": 1 if watchdog else 0}},
            "coreConfig": "FixedPinned"}],
        "systemEvents": []}))
    for fname, text in pous.items():
        write(os.path.join(app, fname), text)


# ---------------- LD: построители модели ----------------

def op(expr, **mod):
    o = {"$type": "Operand", "Expression": expr}
    if mod:
        o["Modifier"] = dict({"$type": "Modifier"}, **mod)
    return o


def seq(*els):
    return {"$type": "Sequence", "Elements": list(els)} if els else {"$type": "Sequence"}


def contact(e, **m):
    return {"$type": "Contact", "Operand": op(e, **m)}


def coil(e, **m):
    return {"$type": "Coil", "Operand": op(e, **m)}


def invar(e):
    return {"$type": "InVariable", "Operand": op(e)}


def pin_in(name, *els):
    p = {"$type": "Pin"}
    if name:
        p["Name"] = name
    return {"$type": "Input", "Pin": p, "Sequence": seq(*els)}


def pin_out(name, target=None):
    p = {"$type": "Pin"}
    if name:
        p["Name"] = name
    o = {"$type": "Output", "Pin": p}
    if target is not None:
        o["OutVariable"] = {"$type": "OutVariable", "Operand": op(target)}
    return o


def block(btype, inputs, outputs, inst=None, en=False, eno=False):
    b = {"$type": "Block", "BlockType": btype, "Instance": op(inst) if inst else {"$type": "Operand"},
         "Inputs": inputs, "Outputs": outputs}
    if en:
        b["En"] = True
    if eno:
        b["Eno"] = True
    return b


def net(nid, sequence, **kw):
    return dict({"$type": "Network", "Id": nid, "Sequence": sequence}, **kw)


def ld_pou(header, decl, networks):
    model = {"$type": "LadderDataModel", "Networks": networks}
    return (f"{header}\n{decl}\n__BEGIN_IMPLEMENTATION('LD')\n"
            + json.dumps(model, indent=2, ensure_ascii=False)
            + "\n__END_IMPLEMENTATION\nEND_PROGRAM\n")


# ---------------- проекты ----------------

ST_MAIN = """\
PROGRAM Main
VAR
    arr : ARRAY[0..3] OF INT;
    dVal : INT := 10;
    iSum : INT;
    iAvg : INT;
    tWait : TON;
    bCmd : BOOL;
    iMode : INT;
    xCopy : INT;
    rLevel : REAL;
END_VAR
// синтетика: те же классы ошибок, что в synthetic_bugs.xml
arr[5] := 1;
dVal := dVal / 0;
iAvg := iSum / 10;
tWait(IN := bCmd, PT := T#0S);
xCopy := xCopy;
IF bCmd THEN
END_IF;
CASE iMode OF
    1: rLevel := 1.5;
    2: rLevel := 2.5;
END_CASE;
WHILE TRUE DO
    iSum := iSum + 1;
END_WHILE;
gvl.missing := 1;
bCmd := bUnknown;
gvl.gLevel := iSum;
GVL_Plant.pLevl := iSum;
END_PROGRAM
"""

# GVL в пространстве имён, метод, действие, интерфейс, структура — формат как в образце
# владельца, проверен компилятором c4-cli
GVL_GVL = """\
{attribute 'qualified_only'}
NAMESPACE gvl
VAR_GLOBAL
    gLevel : INT;
    gAlarm : BOOL;
END_VAR
END_NAMESPACE
"""

GVL_PLANT = """\
{attribute 'qualified_only'}
NAMESPACE GVL_Plant
VAR_GLOBAL
    pLevel : INT;
END_VAR
END_NAMESPACE
"""

# свойство, union и alias — формат из шаблонов «Add Property» / «Add DUT» среды CODESYS 4,
# проверен компилятором c4-cli (ошибку в теле аксессора он показывает на строке .prop.st)
PROP_OK = """\
PROPERTY_GET Gain : INT
  Gain := iOut;
END_PROPERTY

PROPERTY_SET Gain : INT
  iOut := Gain;
END_PROPERTY
"""

PROP_BUG = """\
PROPERTY_GET Gain : INT
  Gain := iOut;
END_PROPERTY

PROPERTY_SET Gain : INT
  iOut := Gain * kGone;
END_PROPERTY
"""

UNION = """\
TYPE U_Word :
UNION
    w : WORD;
    b : ARRAY[0..1] OF BYTE;
END_UNION
END_TYPE
"""

ALIAS = """\
TYPE T_Percent : REAL; END_TYPE
"""

ITF = """\
INTERFACE I_Scaler
END_INTERFACE
"""

STRUCT = """\
TYPE ST_Pump :
STRUCT
    iSpeed : INT;
    wState : WORD;
END_STRUCT
END_TYPE
"""

METH_BUG = """\
METHOD Scale : INT
VAR_INPUT
    iFactor : INT;
END_VAR
Scale := iIn * iFactor;
iOut := kMissing;
END_METHOD
"""

METH_OK = """\
METHOD Scale : INT
VAR_INPUT
    iFactor : INT;
END_VAR
Scale := iIn * iFactor;
END_METHOD
"""

ACT = """\
ACTION Clear
iOut := 0;
END_ACTION
"""

ST_CLEAN_HELPER = """\
FUNCTION_BLOCK FB_Scaler IMPLEMENTS I_Scaler
VAR_INPUT
    iIn : INT;
END_VAR
VAR_OUTPUT
    iOut : INT;
END_VAR
iOut := iIn * 2;
END_FUNCTION_BLOCK
"""

ST_CLEAN_PRG = """\
PROGRAM PLC_PRG
VAR
    fbScale : FB_Scaler;
    stPump : ST_Pump;
    iRes : INT;
    uW : U_Word;
    rPct : T_Percent;
END_VAR
// чистый проект: GVL в пространстве имён, метод, действие, интерфейс, структура
fbScale(iIn := GVL_Plant.pLevel);
iRes := fbScale.Scale(iFactor := 3);
fbScale.Clear();
stPump.iSpeed := iRes;
gvl.gAlarm := stPump.iSpeed > GVL_Plant.pLevel;
fbScale.Gain := iRes;
uW.w := WORD#16#0102;
rPct := INT_TO_REAL(fbScale.Gain);
END_PROGRAM
"""

ST_HELPER = """\
FUNCTION_BLOCK FB_Helper
VAR_INPUT
    iIn : INT;
END_VAR
VAR_OUTPUT
    iOut : INT;
END_VAR
iOut := iIn * 2;
END_FUNCTION_BLOCK
"""

ST_PRG = """\
PROGRAM PLC_PRG
VAR
END_VAR
Main();
END_PROGRAM
"""

LD_CELLS_DECL = """\
VAR
    bStart, bStop, bAux, bAlarm : BOOL;
    bRun, bLamp, bHorn, bLatch, bEdge, bFall : BOOL;
    bOut1, bOut2, bOut3, bOut4, bGt : BOOL;
    tDelay : TON;
    tElapsed : TIME;
    iA, iB, iSum : INT;
END_VAR
"""

LD_CELLS = [
    net("c1", seq(contact("bStart"), contact("bStop", Negation=True), coil("bRun")),
        Title="Пуск: последовательно, нормально замкнутый"),
    net("c2", seq({"$type": "ParallelClosed", "Branches": [seq(contact("bStart")), seq(contact("bAux"))]},
                  contact("bAlarm", Negation=True), coil("bLamp"))),
    net("c3", seq(contact("bRun"), coil("bHorn", Negation=True))),
    net("c4", seq(contact("bAlarm"), coil("bLatch", Storage="Set"))),
    net("c5", seq(contact("bStop"), coil("bLatch", Storage="Reset"))),
    net("c6", seq(contact("bStart", Edge="Rising"), coil("bEdge"))),
    net("c7", seq(contact("bStop", Edge="Falling"), coil("bFall"))),
    net("c8", seq(contact("bRun"), {"$type": "ParallelOpen", "Branches": [
        seq(coil("bOut1")), seq(contact("bAux"), coil("bOut2"))]})),
    net("c9", seq(contact("bRun"),
                  block("TON", [pin_in("IN"), pin_in("PT", invar("T#5S"))],
                        [pin_out("Q"), pin_out("ET", "tElapsed")], inst="tDelay"),
                  coil("bOut3"))),
    net("c10", seq(contact("bRun"),
                   block("ADD", [pin_in("EN"), pin_in(None, invar("iA")), pin_in(None, invar("iB"))],
                         [pin_out("ENO"), pin_out(None, "iSum")], en=True, eno=True),
                   coil("bOut4"))),
    net("c11", seq(block("GT", [pin_in(None, invar("iSum")), pin_in(None, invar("100"))],
                         [pin_out(None)]),
                   coil("bGt"))),
    net("c12", seq(contact("bAlarm"), {"$type": "Jump", "Target": "skip"})),
    net("c13", seq(contact("bStop"), {"$type": "Return"}), Label="skip"),
    # ST-блок в цепи: код проверяется как ST, комментарий // внутри не съедает код
    net("c14", seq(contact("bRun"), {"$type": "StructuredTextBlock",
                                     "Code": "// сумма двух входов\niSum := iA + iB;"},
                   coil("bOut1"))),
]

LD_BUGS_DECL = """\
VAR
    bRun, bSelf, bOut : BOOL;
    tZero : TON;
    iA, iQ : INT;
END_VAR
"""

LD_BUGS = [
    net("b1", seq(contact("bRun"),
                  block("TON", [pin_in("IN"), pin_in("PT", invar("T#0S"))], [pin_out("Q")],
                        inst="tZero"),
                  coil("bOut"))),
    net("b2", seq(block("DIV", [pin_in(None, invar("iA")), pin_in(None, invar("0"))],
                        [pin_out(None, "iQ")]))),
    net("b3", seq(contact("bSelf"), coil("bSelf"))),
    net("b4", seq(contact("bMissing"), coil("bOut"))),
    net("b5", seq(contact("bRun"), {"$type": "FutureElement", "Operand": op("bRun")}, coil("bOut"))),
    net("b6", seq(contact("bRun"), {"$type": "StructuredTextBlock", "Code": "iQ := iA + kGone;"})),
]


def main():
    project("st_bugs", {"Main.prg.st": ST_MAIN, "FB_Helper.fb.st": ST_HELPER,
                        "FB_Helper.fb.st^/Scale.meth.st": METH_BUG,
                        "FB_Helper.fb.st^/Gain.prop.st": PROP_BUG,
                        "gvl.gvl": GVL_GVL, "GVL_Plant.gvl": GVL_PLANT,
                        "PLC_PRG.prg.st": ST_PRG}, ["PLC_PRG"],
            # конфигурация задач — объект с произвольным именем (так в живом проекте)
            tasks_file="main.json")
    project("st_clean", {
        "PLC_PRG.prg.st": ST_CLEAN_PRG, "FB_Scaler.fb.st": ST_CLEAN_HELPER,
        "FB_Scaler.fb.st^/Scale.meth.st": METH_OK, "FB_Scaler.fb.st^/Clear.act.st": ACT,
        "FB_Scaler.fb.st^/Gain.prop.st": PROP_OK, "U_Word.union": UNION, "T_Percent.alias": ALIAS,
        "I_Scaler.itf": ITF, "ST_Pump.struct": STRUCT, "gvl.gvl": GVL_GVL,
        "GVL_Plant.gvl": GVL_PLANT}, ["PLC_PRG"], watchdog=True)
    project("ld_cells", {
        "cells.prg.ld": ld_pou("PROGRAM cells", LD_CELLS_DECL, LD_CELLS),
        "PLC_PRG.prg.st": ST_PRG.replace("Main();", "cells();")}, ["PLC_PRG"], watchdog=True)
    project("ld_bugs", {
        "bugs.prg.ld": ld_pou("PROGRAM bugs", LD_BUGS_DECL, LD_BUGS),
        "PLC_PRG.prg.st": ST_PRG.replace("Main();", "bugs();")}, ["PLC_PRG"], watchdog=True)
    write(os.path.join(OUT, "plant.fbsws"), jdump({"projects": ["st_bugs.fbsdev/"]}))
    print("готово:", OUT)


if __name__ == "__main__":
    main()
