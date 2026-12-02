#!/usr/bin/env python3
"""Тестовый ИТП на CODESYS 4 для замера линтера (tests/fixtures/c4/).

Программа написана с нуля, без объектов заказчика, и собирается компилятором CODESYS 4
(`c4-cli bootapp compile`). Состав — как у типового ИТП: отопление по графику с
ограничением по обратке, пара циркуляционных насосов с ротацией и резервом, ГВС, подпитка
по давлению (LD), сводная авария.

  itp_clean.fbsdev — рабочая программа: линтер не должен находить в ней ошибок по коду
  itp_bugs.fbsdev  — та же программа с ошибками, типичными для ИТП (BUGS ниже): по каждой
                     известно правило, которое обязано её поймать, или что её не ловит
                     никакое правило (логика, которую статикой не проверить)

Запуск: .venv/bin/python tools/c4_itp.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c4_fixtures import (block, coil, contact, invar, ld_pou, net, pin_in,  # noqa: E402
                         pin_out, project, seq)

GVL_IO = """\
{attribute 'qualified_only'}
NAMESPACE io
VAR_GLOBAL
    // аналоговые входы: значение и признак неисправности канала (обрыв, КЗ, вне диапазона)
    rTOutdoor : REAL;            // T наружного воздуха, °C
    bTOutdoorFault : BOOL;
    rTHeatSupply : REAL;         // T подачи отопления после смешения, °C
    bTHeatSupplyFault : BOOL;
    rTHeatReturn : REAL;         // T обратки отопления, °C
    bTHeatReturnFault : BOOL;
    rTDhw : REAL;                // T горячей воды, °C
    bTDhwFault : BOOL;
    rPHeatReturn : REAL;         // давление в обратке отопления, бар
    bPHeatReturnFault : BOOL;
    // дискретные входы
    bPump1Run, bPump2Run : BOOL;     // подтверждение работы циркуляционных насосов
    bPump1Fault, bPump2Fault : BOOL; // авария преобразователя / автомата насоса
    bDryRun : BOOL;                  // сухой ход подпиточного насоса
    bAckButton : BOOL;               // квитирование аварий с двери шкафа
    // выходы
    rHeatValve : REAL;           // клапан отопления, %
    rDhwValve : REAL;            // клапан ГВС, %
    bPump1Cmd, bPump2Cmd : BOOL;
    bMakeupPumpCmd : BOOL;
    bAlarmLamp : BOOL;
END_VAR
END_NAMESPACE
"""

GVL_PAR = """\
{attribute 'qualified_only'}
NAMESPACE par
VAR_GLOBAL
    // температурный график: наружная -> подача
    rCurveTOut : ARRAY[0..4] OF REAL := [-30.0, -15.0, 0.0, 10.0, 20.0];
    rCurveTSup : ARRAY[0..4] OF REAL := [95.0, 80.0, 62.0, 48.0, 35.0];
    rTOutSeasonEnd : REAL := 10.0;   // выше — отопление не нужно
    rTOutFaultCurve : REAL := -15.0; // наружный датчик неисправен — график как при -15
    rTReturnMax : REAL := 70.0;      // ограничение по обратке
    rReturnGain : REAL := 2.0;       // на сколько снижать подачу на градус превышения
    rHeatValveFault : REAL := 30.0;  // датчик подачи неисправен — клапан держит это положение
    rTDhwSet : REAL := 60.0;
    rPMakeupOn : REAL := 2.5;        // подпитка включается ниже, бар
    rPMakeupOff : REAL := 3.0;       // и выключается выше, бар
    tPumpRotation : TIME := T#168H;  // смена ведущего насоса
    tPumpFbDelay : TIME := T#10S;    // ожидание подтверждения работы насоса
    tMakeupMax : TIME := T#15M;      // дольше — утечка, подпитка блокируется
END_VAR
END_NAMESPACE
"""

ENUM_MODE = """\
TYPE E_Mode :
(
    Off := 0,
    Auto := 1,
    Manual := 2
);
END_TYPE
"""

F_CURVE = """\
FUNCTION F_HeatCurve : REAL
VAR_INPUT
    rTOut : REAL;
END_VAR
VAR
    i : INT;
    rK : REAL;
END_VAR
// линейная интерполяция графика; за краями — крайние точки
IF rTOut <= par.rCurveTOut[0] THEN
    F_HeatCurve := par.rCurveTSup[0];
ELSIF rTOut >= par.rCurveTOut[4] THEN
    F_HeatCurve := par.rCurveTSup[4];
ELSE
    F_HeatCurve := par.rCurveTSup[4];
    FOR i := 1 TO 4 DO
        IF rTOut <= par.rCurveTOut[i] THEN
            rK := (rTOut - par.rCurveTOut[i - 1]) / (par.rCurveTOut[i] - par.rCurveTOut[i - 1]);
            F_HeatCurve := par.rCurveTSup[i - 1] + rK * (par.rCurveTSup[i] - par.rCurveTSup[i - 1]);
            EXIT;
        END_IF
    END_FOR
END_IF
END_FUNCTION
"""

FB_PI = """\
FUNCTION_BLOCK FB_PI
VAR_INPUT
    bEnable : BOOL;
    rSet : REAL;
    rAct : REAL;
    rKp : REAL := 2.0;
    rTi : REAL := 120.0;      // постоянная интегрирования, с
    rCycle : REAL := 0.1;     // цикл задачи, с
    rOutMin : REAL := 0.0;
    rOutMax : REAL := 100.0;
END_VAR
VAR_OUTPUT
    rOut : REAL;
END_VAR
VAR
    rE : REAL;
    rI : REAL;
END_VAR
IF NOT bEnable THEN
    rI := 0.0;
    rOut := rOutMin;
    RETURN;
END_IF
rE := rSet - rAct;
IF rTi > 0.0 THEN
    rI := rI + rKp * rE * rCycle / rTi;
END_IF
// интеграл не уходит за пределы выхода, иначе регулятор долго выходит из насыщения
rI := LIMIT(rOutMin, rI, rOutMax);
rOut := LIMIT(rOutMin, rKp * rE + rI, rOutMax);
END_FUNCTION_BLOCK
"""

FB_PUMPS = """\
FUNCTION_BLOCK FB_PumpPair
VAR_INPUT
    bRequest : BOOL;              // контур требует циркуляцию
    bRun1 : BOOL;                 // подтверждение работы
    bRun2 : BOOL;
    bFault1 : BOOL;               // авария преобразователя / автомата
    bFault2 : BOOL;
    tRotation : TIME;
    tFbDelay : TIME;
END_VAR
VAR_OUTPUT
    bCmd1 : BOOL;
    bCmd2 : BOOL;
    bLost1 : BOOL;                // насос не подтвердил работу: вне ротации до квитирования
    bLost2 : BOOL;
    bAlarm : BOOL;                // циркуляция нужна, а исправного насоса нет
END_VAR
VAR
    iDuty : INT := 1;             // ведущий насос
    tRot : TON;
    tFb1 : TON;
    tFb2 : TON;
END_VAR
// подтверждение работы: команда есть, а контроля нет дольше tFbDelay
tFb1(IN := bCmd1 AND NOT bRun1, PT := tFbDelay);
tFb2(IN := bCmd2 AND NOT bRun2, PT := tFbDelay);
IF tFb1.Q OR bFault1 THEN
    bLost1 := TRUE;
END_IF
IF tFb2.Q OR bFault2 THEN
    bLost2 := TRUE;
END_IF
// ротация по наработке ведущего
tRot(IN := bRequest, PT := tRotation);
IF tRot.Q THEN
    tRot(IN := FALSE);
    iDuty := 3 - iDuty;
END_IF
// ведущий потерян — работает резервный
IF iDuty = 1 AND bLost1 AND NOT bLost2 THEN
    iDuty := 2;
ELSIF iDuty = 2 AND bLost2 AND NOT bLost1 THEN
    iDuty := 1;
END_IF
bCmd1 := bRequest AND iDuty = 1 AND NOT bLost1;
bCmd2 := bRequest AND iDuty = 2 AND NOT bLost2;
bAlarm := bRequest AND bLost1 AND bLost2;
END_FUNCTION_BLOCK
"""

METH_ACK = """\
METHOD AckFaults : BOOL
// квитирование: насосы возвращаются в ротацию; авария преобразователя, если не ушла,
// снова выведет насос на следующем цикле
bLost1 := FALSE;
bLost2 := FALSE;
tFb1(IN := FALSE);
tFb2(IN := FALSE);
AckFaults := TRUE;
END_METHOD
"""

PRG_HEATING = """\
PROGRAM Heating
VAR
    eMode : E_Mode := E_Mode.Auto;
    rManualValve : REAL;          // положение клапана в ручном режиме, %
    rTSupSet : REAL;              // уставка подачи, °C
    bSeason : BOOL;
    fbPI : FB_PI;
    fbPumps : FB_PumpPair;
END_VAR
// сезон: наружная ниже границы; при неисправном датчике отопление не выключаем
bSeason := io.bTOutdoorFault OR io.rTOutdoor < par.rTOutSeasonEnd;
// уставка подачи по графику
IF io.bTOutdoorFault THEN
    rTSupSet := F_HeatCurve(rTOut := par.rTOutFaultCurve);
ELSE
    rTSupSet := F_HeatCurve(rTOut := io.rTOutdoor);
END_IF
// ограничение по обратке: превышение снижает уставку подачи
IF NOT io.bTHeatReturnFault AND io.rTHeatReturn > par.rTReturnMax THEN
    rTSupSet := rTSupSet - (io.rTHeatReturn - par.rTReturnMax) * par.rReturnGain;
END_IF
fbPumps(bRequest := bSeason AND eMode <> E_Mode.Off,
        bRun1 := io.bPump1Run, bRun2 := io.bPump2Run,
        bFault1 := io.bPump1Fault, bFault2 := io.bPump2Fault,
        tRotation := par.tPumpRotation, tFbDelay := par.tPumpFbDelay);
io.bPump1Cmd := fbPumps.bCmd1;
io.bPump2Cmd := fbPumps.bCmd2;
fbPI(bEnable := eMode = E_Mode.Auto AND bSeason AND NOT io.bTHeatSupplyFault,
     rSet := rTSupSet, rAct := io.rTHeatSupply);
CASE eMode OF
    E_Mode.Auto:
        IF NOT bSeason THEN
            io.rHeatValve := 0.0;
        ELSIF io.bTHeatSupplyFault THEN
            io.rHeatValve := par.rHeatValveFault;
        ELSE
            io.rHeatValve := fbPI.rOut;
        END_IF
    E_Mode.Manual:
        io.rHeatValve := LIMIT(0.0, rManualValve, 100.0);
ELSE
    io.rHeatValve := 0.0;
END_CASE
END_PROGRAM
"""

PRG_DHW = """\
PROGRAM Dhw
VAR
    fbPI : FB_PI := (rKp := 3.0, rTi := 60.0);
END_VAR
// ГВС: при неисправном датчике клапан закрыт — перегрев воды опаснее остывания
fbPI(bEnable := NOT io.bTDhwFault, rSet := par.rTDhwSet, rAct := io.rTDhw);
IF io.bTDhwFault THEN
    io.rDhwValve := 0.0;
ELSE
    io.rDhwValve := fbPI.rOut;
END_IF
END_PROGRAM
"""

MAKEUP_DECL = """\
VAR
    bMakeup : BOOL;               // подпитка идёт
    bPFull : BOOL;                // давление восстановлено
    bTimeout : BOOL;              // подпитка дольше нормы — утечка, блокировка до квитирования
    tMax : TON;
END_VAR
VAR_INPUT
    bAck : BOOL;                  // квитирование (пишет Alarms)
END_VAR
"""


def makeup_networks(pt="par.tMakeupMax", dry="io.bDryRun"):
    return [
        net("m1", seq(block("LT", [pin_in(None, invar("io.rPHeatReturn")),
                                   pin_in(None, invar("par.rPMakeupOn"))], [pin_out(None)]),
                      contact(dry, Negation=True), contact("io.bPHeatReturnFault", Negation=True),
                      contact("bTimeout", Negation=True), coil("bMakeup", Storage="Set")),
            Title="Давление ниже порога — пуск подпитки"),
        net("m2", seq(block("GE", [pin_in(None, invar("io.rPHeatReturn")),
                                   pin_in(None, invar("par.rPMakeupOff"))], [pin_out(None)]),
                      coil("bPFull")),
            Title="Давление восстановлено"),
        net("m3", seq({"$type": "ParallelClosed", "Branches": [
            seq(contact("bPFull")), seq(contact(dry)), seq(contact("io.bPHeatReturnFault")),
            seq(contact("bTimeout"))]}, coil("bMakeup", Storage="Reset")),
            Title="Останов: давление набрано, сухой ход, датчик неисправен или таймаут"),
        net("m4", seq(contact("bMakeup"),
                      block("TON", [pin_in("IN"), pin_in("PT", invar(pt))], [pin_out("Q")],
                            inst="tMax"),
                      coil("bTimeout", Storage="Set")),
            Title="Подпитка дольше нормы — утечка"),
        net("m5", seq(contact("bAck"), coil("bTimeout", Storage="Reset")), Title="Квитирование"),
        net("m6", seq(contact("bMakeup"), coil("io.bMakeupPumpCmd")), Title="Насос подпитки"),
    ]


PRG_ALARMS = """\
PROGRAM Alarms
VAR
    rtAck : R_TRIG;
    bAny : BOOL;
END_VAR
rtAck(CLK := io.bAckButton);
Makeup.bAck := rtAck.Q;
IF rtAck.Q THEN
    Heating.fbPumps.AckFaults();
END_IF
bAny := io.bTOutdoorFault OR io.bTHeatSupplyFault OR io.bTHeatReturnFault
     OR io.bTDhwFault OR io.bPHeatReturnFault OR io.bDryRun
     OR Heating.fbPumps.bAlarm OR Heating.fbPumps.bLost1 OR Heating.fbPumps.bLost2
     OR Makeup.bTimeout;
io.bAlarmLamp := bAny;
END_PROGRAM
"""

PRG_MAIN = """\
PROGRAM PLC_PRG
VAR
END_VAR
Heating();
Dhw();
Makeup();
Alarms();
END_PROGRAM
"""

# Ошибки, типичные для ИТП: (файл, было, стало, правило, которое обязано поймать или None).
# None — логическая ошибка, которую статикой не увидеть: линтер должен о ней молчать, а не
# выдумывать находку; такие строки показывают честную границу проверки.
BUGS = [
    ("FB_PumpPair.fb.st", "tFb2(IN := bCmd2 AND NOT bRun2, PT := tFbDelay);\n", "",
     "uncalled-timer"),     # вызов второго таймера потерян при копировании
    ("F_HeatCurve.fn.st", "FOR i := 1 TO 4 DO", "FOR i := 1 TO 5 DO",
     "array-bounds"),       # граница цикла не совпала с массивом из пяти точек
    ("Dhw.prg.st", "    io.rDhwValve := 0.0;\nELSE", "    io.rDhwValve := 100.0;\nELSE",
     "heating-dhw-fault-opens"),  # при отказе датчика ГВС клапан открыт — ошпаривание
    ("Heating.prg.st", "ELSE\n    io.rHeatValve := 0.0;\nEND_CASE", "END_CASE",
     "case-without-else"),  # режим Off не обработан, клапан остаётся где был
    ("Heating.prg.st", "    rTSupSet := rTSupSet - (", "    rTSupSet := rTSupSet + (",
     None),                 # ограничение по обратке с обратным знаком
    ("GVL_Par.gvl", "rPMakeupOn : REAL := 2.5;", "rPMakeupOn : REAL := 3.2;",
     None),                 # порог пуска выше порога останова — подпитка тактует
]
LD_BUGS = [
    ("T#0S", "timer-zero-pt"),          # PT таймаута подпитки задан нулём
    ("io.bDryRn", "undeclared-variable"),  # опечатка в имени сухого хода
]


def sources(pt="par.tMakeupMax", dry="io.bDryRun"):
    return {
        "GVL_IO.gvl": GVL_IO, "GVL_Par.gvl": GVL_PAR, "E_Mode.enum": ENUM_MODE,
        "F_HeatCurve.fn.st": F_CURVE, "FB_PI.fb.st": FB_PI, "FB_PumpPair.fb.st": FB_PUMPS,
        "FB_PumpPair.fb.st^/AckFaults.meth.st": METH_ACK,
        "Heating.prg.st": PRG_HEATING, "Dhw.prg.st": PRG_DHW,
        "Makeup.prg.ld": ld_pou("PROGRAM Makeup", MAKEUP_DECL, makeup_networks(pt, dry)),
        "Alarms.prg.st": PRG_ALARMS, "PLC_PRG.prg.st": PRG_MAIN,
    }


def main():
    project("itp_clean", sources(), ["PLC_PRG"], watchdog=True, interval=100000)
    bugs = sources(pt=LD_BUGS[0][0], dry=LD_BUGS[1][0])
    for fname, old, new, _rule in BUGS:
        assert bugs[fname].count(old) == 1, (fname, old)
        bugs[fname] = bugs[fname].replace(old, new)
    # и сторожевой таймер задачи выключен
    project("itp_bugs", bugs, ["PLC_PRG"], watchdog=False, interval=100000)
    print("готово: itp_clean.fbsdev, itp_bugs.fbsdev")


if __name__ == "__main__":
    main()
