PROGRAM bugs
VAR
    bRun, bSelf, bOut : BOOL;
    tZero : TON;
    iA, iQ : INT;
END_VAR

__BEGIN_IMPLEMENTATION('LD')
{
  "$type": "LadderDataModel",
  "Networks": [
    {
      "$type": "Network",
      "Id": "b1",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bRun"
            }
          },
          {
            "$type": "Block",
            "BlockType": "TON",
            "Instance": {
              "$type": "Operand",
              "Expression": "tZero"
            },
            "Inputs": [
              {
                "$type": "Input",
                "Pin": {
                  "$type": "Pin",
                  "Name": "IN"
                },
                "Sequence": {
                  "$type": "Sequence"
                }
              },
              {
                "$type": "Input",
                "Pin": {
                  "$type": "Pin",
                  "Name": "PT"
                },
                "Sequence": {
                  "$type": "Sequence",
                  "Elements": [
                    {
                      "$type": "InVariable",
                      "Operand": {
                        "$type": "Operand",
                        "Expression": "T#0S"
                      }
                    }
                  ]
                }
              }
            ],
            "Outputs": [
              {
                "$type": "Output",
                "Pin": {
                  "$type": "Pin",
                  "Name": "Q"
                }
              }
            ]
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bOut"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "b2",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Block",
            "BlockType": "DIV",
            "Instance": {
              "$type": "Operand"
            },
            "Inputs": [
              {
                "$type": "Input",
                "Pin": {
                  "$type": "Pin"
                },
                "Sequence": {
                  "$type": "Sequence",
                  "Elements": [
                    {
                      "$type": "InVariable",
                      "Operand": {
                        "$type": "Operand",
                        "Expression": "iA"
                      }
                    }
                  ]
                }
              },
              {
                "$type": "Input",
                "Pin": {
                  "$type": "Pin"
                },
                "Sequence": {
                  "$type": "Sequence",
                  "Elements": [
                    {
                      "$type": "InVariable",
                      "Operand": {
                        "$type": "Operand",
                        "Expression": "0"
                      }
                    }
                  ]
                }
              }
            ],
            "Outputs": [
              {
                "$type": "Output",
                "Pin": {
                  "$type": "Pin"
                },
                "OutVariable": {
                  "$type": "OutVariable",
                  "Operand": {
                    "$type": "Operand",
                    "Expression": "iQ"
                  }
                }
              }
            ]
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "b3",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bSelf"
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bSelf"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "b4",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bMissing"
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bOut"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "b5",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bRun"
            }
          },
          {
            "$type": "FutureElement",
            "Operand": {
              "$type": "Operand",
              "Expression": "bRun"
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bOut"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "b6",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bRun"
            }
          },
          {
            "$type": "StructuredTextBlock",
            "Code": "iQ := iA + kGone;"
          }
        ]
      }
    }
  ]
}
__END_IMPLEMENTATION
END_PROGRAM
