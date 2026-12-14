FUNCTION ClampIndex : INT
VAR_INPUT
    iIndex : INT;
END_VAR
ClampIndex := LIMIT(0, iIndex, 4);
END_FUNCTION
