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
