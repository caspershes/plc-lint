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
