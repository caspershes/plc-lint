PROGRAM Makeup
VAR
    bMakeup : BOOL;               // подпитка идёт
    bPFull : BOOL;                // давление восстановлено
    bTimeout : BOOL;              // подпитка дольше нормы — утечка, блокировка до квитирования
    tMax : TON;
END_VAR
VAR_INPUT
    bAck : BOOL;                  // квитирование (пишет Alarms)
END_VAR

__BEGIN_IMPLEMENTATION('LD')
{
  "$type": "LadderDataModel",
  "Networks": [
    {
      "$type": "Network",
      "Id": "m1",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Block",
            "BlockType": "LT",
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
                        "Expression": "io.rPHeatReturn"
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
                        "Expression": "par.rPMakeupOn"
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
                }
              }
            ]
          },
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "io.bDryRun",
              "Modifier": {
                "$type": "Modifier",
                "Negation": true
              }
            }
          },
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "io.bPHeatReturnFault",
              "Modifier": {
                "$type": "Modifier",
                "Negation": true
              }
            }
          },
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bTimeout",
              "Modifier": {
                "$type": "Modifier",
                "Negation": true
              }
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bMakeup",
              "Modifier": {
                "$type": "Modifier",
                "Storage": "Set"
              }
            }
          }
        ]
      },
      "Title": "Давление ниже порога — пуск подпитки"
    },
    {
      "$type": "Network",
      "Id": "m2",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Block",
            "BlockType": "GE",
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
                        "Expression": "io.rPHeatReturn"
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
                        "Expression": "par.rPMakeupOff"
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
                }
              }
            ]
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bPFull"
            }
          }
        ]
      },
      "Title": "Давление восстановлено"
    },
    {
      "$type": "Network",
      "Id": "m3",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "ParallelClosed",
            "Branches": [
              {
                "$type": "Sequence",
                "Elements": [
                  {
                    "$type": "Contact",
                    "Operand": {
                      "$type": "Operand",
                      "Expression": "bPFull"
                    }
                  }
                ]
              },
              {
                "$type": "Sequence",
                "Elements": [
                  {
                    "$type": "Contact",
                    "Operand": {
                      "$type": "Operand",
                      "Expression": "io.bDryRun"
                    }
                  }
                ]
              },
              {
                "$type": "Sequence",
                "Elements": [
                  {
                    "$type": "Contact",
                    "Operand": {
                      "$type": "Operand",
                      "Expression": "io.bPHeatReturnFault"
                    }
                  }
                ]
              },
              {
                "$type": "Sequence",
                "Elements": [
                  {
                    "$type": "Contact",
                    "Operand": {
                      "$type": "Operand",
                      "Expression": "bTimeout"
                    }
                  }
                ]
              }
            ]
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bMakeup",
              "Modifier": {
                "$type": "Modifier",
                "Storage": "Reset"
              }
            }
          }
        ]
      },
      "Title": "Останов: давление набрано, сухой ход, датчик неисправен или таймаут"
    },
    {
      "$type": "Network",
      "Id": "m4",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bMakeup"
            }
          },
          {
            "$type": "Block",
            "BlockType": "TON",
            "Instance": {
              "$type": "Operand",
              "Expression": "tMax"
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
                        "Expression": "par.tMakeupMax"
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
              "Expression": "bTimeout",
              "Modifier": {
                "$type": "Modifier",
                "Storage": "Set"
              }
            }
          }
        ]
      },
      "Title": "Подпитка дольше нормы — утечка"
    },
    {
      "$type": "Network",
      "Id": "m5",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bAck"
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bTimeout",
              "Modifier": {
                "$type": "Modifier",
                "Storage": "Reset"
              }
            }
          }
        ]
      },
      "Title": "Квитирование"
    },
    {
      "$type": "Network",
      "Id": "m6",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bMakeup"
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "io.bMakeupPumpCmd"
            }
          }
        ]
      },
      "Title": "Насос подпитки"
    }
  ]
}
__END_IMPLEMENTATION
END_PROGRAM
