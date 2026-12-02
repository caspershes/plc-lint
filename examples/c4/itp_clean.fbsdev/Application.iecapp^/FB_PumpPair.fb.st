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
