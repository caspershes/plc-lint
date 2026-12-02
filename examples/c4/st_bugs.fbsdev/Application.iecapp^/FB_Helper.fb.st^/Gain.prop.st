PROPERTY_GET Gain : INT
  Gain := iOut;
END_PROPERTY

PROPERTY_SET Gain : INT
  iOut := Gain * kGone;
END_PROPERTY
