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
