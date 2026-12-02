METHOD AckFaults : BOOL
// квитирование: насосы возвращаются в ротацию; авария преобразователя, если не ушла,
// снова выведет насос на следующем цикле
bLost1 := FALSE;
bLost2 := FALSE;
tFb1(IN := FALSE);
tFb2(IN := FALSE);
AckFaults := TRUE;
END_METHOD
