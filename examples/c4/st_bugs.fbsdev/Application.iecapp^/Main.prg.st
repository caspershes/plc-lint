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
