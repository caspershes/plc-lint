PROGRAM PLC_PRG
VAR
    fbScale : FB_Scaler;
    stPump : ST_Pump;
    iRes : INT;
END_VAR
// чистый проект: GVL в пространстве имён, метод, действие, интерфейс, структура
fbScale(iIn := GVL_Plant.pLevel);
iRes := fbScale.Scale(iFactor := 3);
fbScale.Clear();
stPump.iSpeed := iRes;
gvl.gAlarm := stPump.iSpeed > GVL_Plant.pLevel;
END_PROGRAM
