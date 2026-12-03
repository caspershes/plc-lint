PROGRAM cells
VAR
    bStart, bStop, bAux, bAlarm : BOOL;
    bRun, bLamp, bHorn, bLatch, bEdge, bFall : BOOL;
    bOut1, bOut2, bOut3, bOut4, bGt : BOOL;
    tDelay : TON;
    tElapsed : TIME;
    iA, iB, iSum : INT;
END_VAR

__BEGIN_IMPLEMENTATION('LD')
{
  "$type": "LadderDataModel",
  "Networks": [
    {
      "$type": "Network",
      "Id": "c1",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bStart"
            }
          },
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bStop",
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
              "Expression": "bRun"
            }
          }
        ]
      },
      "Title": "Пуск: последовательно, нормально замкнутый"
    },
    {
      "$type": "Network",
      "Id": "c2",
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
                      "Expression": "bStart"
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
                      "Expression": "bAux"
                    }
                  }
                ]
              }
            ]
          },
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bAlarm",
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
              "Expression": "bLamp"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c3",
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
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bHorn",
              "Modifier": {
                "$type": "Modifier",
                "Negation": true
              }
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c4",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bAlarm"
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bLatch",
              "Modifier": {
                "$type": "Modifier",
                "Storage": "Set"
              }
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c5",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bStop"
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bLatch",
              "Modifier": {
                "$type": "Modifier",
                "Storage": "Reset"
              }
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c6",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bStart",
              "Modifier": {
                "$type": "Modifier",
                "Edge": "Rising"
              }
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bEdge"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c7",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bStop",
              "Modifier": {
                "$type": "Modifier",
                "Edge": "Falling"
              }
            }
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bFall"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c8",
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
            "$type": "ParallelOpen",
            "Branches": [
              {
                "$type": "Sequence",
                "Elements": [
                  {
                    "$type": "Coil",
                    "Operand": {
                      "$type": "Operand",
                      "Expression": "bOut1"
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
                      "Expression": "bAux"
                    }
                  },
                  {
                    "$type": "Coil",
                    "Operand": {
                      "$type": "Operand",
                      "Expression": "bOut2"
                    }
                  }
                ]
              }
            ]
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c9",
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
              "Expression": "tDelay"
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
                        "Expression": "T#5S"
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
              },
              {
                "$type": "Output",
                "Pin": {
                  "$type": "Pin",
                  "Name": "ET"
                },
                "OutVariable": {
                  "$type": "OutVariable",
                  "Operand": {
                    "$type": "Operand",
                    "Expression": "tElapsed"
                  }
                }
              }
            ]
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bOut3"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c10",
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
            "BlockType": "ADD",
            "Instance": {
              "$type": "Operand"
            },
            "Inputs": [
              {
                "$type": "Input",
                "Pin": {
                  "$type": "Pin",
                  "Name": "EN"
                },
                "Sequence": {
                  "$type": "Sequence"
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
                        "Expression": "iB"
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
                  "Name": "ENO"
                }
              },
              {
                "$type": "Output",
                "Pin": {
                  "$type": "Pin"
                },
                "OutVariable": {
                  "$type": "OutVariable",
                  "Operand": {
                    "$type": "Operand",
                    "Expression": "iSum"
                  }
                }
              }
            ],
            "En": true,
            "Eno": true
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bOut4"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c11",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Block",
            "BlockType": "GT",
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
                        "Expression": "iSum"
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
                        "Expression": "100"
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
              "Expression": "bGt"
            }
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c12",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bAlarm"
            }
          },
          {
            "$type": "Jump",
            "Target": "skip"
          }
        ]
      }
    },
    {
      "$type": "Network",
      "Id": "c13",
      "Sequence": {
        "$type": "Sequence",
        "Elements": [
          {
            "$type": "Contact",
            "Operand": {
              "$type": "Operand",
              "Expression": "bStop"
            }
          },
          {
            "$type": "Return"
          }
        ]
      },
      "Label": "skip"
    },
    {
      "$type": "Network",
      "Id": "c14",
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
            "Code": "// сумма двух входов\niSum := iA + iB;"
          },
          {
            "$type": "Coil",
            "Operand": {
              "$type": "Operand",
              "Expression": "bOut1"
            }
          }
        ]
      }
    }
  ]
}
__END_IMPLEMENTATION
END_PROGRAM
