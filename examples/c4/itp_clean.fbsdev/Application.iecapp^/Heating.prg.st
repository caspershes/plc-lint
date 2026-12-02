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
