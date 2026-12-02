PROGRAM Dhw
VAR
    fbPI : FB_PI := (rKp := 3.0, rTi := 60.0);
END_VAR
// ГВС: при неисправном датчике клапан закрыт — перегрев воды опаснее остывания
fbPI(bEnable := NOT io.bTDhwFault, rSet := par.rTDhwSet, rAct := io.rTDhw);
IF io.bTDhwFault THEN
    io.rDhwValve := 100.0;
ELSE
    io.rDhwValve := fbPI.rOut;
END_IF
END_PROGRAM
