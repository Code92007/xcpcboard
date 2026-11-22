'use strict';
// Fixed forecasts from the public snapshots documented in docs/medal-predictions-20261108.md and docs/medal-predictions-20261115.md.
// Preserve original fields and append updates; the last update supplies the displayed conclusion.
globalThis.XCPCMedalPredictions = {
  "fec9abedf2b2ff755b88": {
    "station": "nanjing",
    "start": 1794101400.0,
    "as_of": 1794105331,
    "elapsed_minutes": 66,
    "lines": [
      {
        "medal": "gold",
        "solved": 6,
        "penalty": 900,
        "solved_range": [
          5,
          7
        ],
        "penalty_range": [
          700,
          1200
        ]
      },
      {
        "medal": "silver",
        "solved": 4,
        "penalty": 550,
        "solved_range": [
          3,
          5
        ],
        "penalty_range": [
          350,
          800
        ]
      },
      {
        "medal": "bronze",
        "solved": 2,
        "penalty": 300,
        "solved_range": [
          2,
          3
        ],
        "penalty_range": [
          150,
          500
        ]
      }
    ],
    "basis": "参考 39 场 ICPC 历史区域赛在相同进度的过题分布。当前有 332 支正式队，榜首 4 题，正式队达到 3 题的仅 11 支；中档题通过率较低，铜线偏向 2 题。",
    "caveat": "仍处于前半程，金线在 5–6 题间分歧较大；若最终是 5 题，罚时中心更接近 750 分钟。获奖名额和并列以官方为准。",
    "sources": [
      {
        "label": "官方原榜",
        "url": "https://board.xcpcio.com/icpc/51st/nanjing?group=official"
      },
      {
        "label": "历史公开数据",
        "url": "https://github.com/xcpcio/board-data"
      }
    ],
    "updates": [
      {
        "id": "calibration-20261108-1222",
        "title": "历史误差校准",
        "as_of": 1794111758,
        "elapsed_minutes": 173,
        "basis": "当前正式队金银铜边缘为 4 题 / 382 分、3 题 / 419 分、2 题 / 257 分。F、H 已分别有 73、82 支正式队通过，中档题扩散后，铜线由初版 2 题上调至 3 题。最邻近历史包括 2022、2024 年南京及 2024 年沈阳，6 / 4 / 3 题仍是主要判断。",
        "caveat": "同题数罚时范围以主判题数成立为条件；金线仍有 5–7 题的分歧。历史参考范围不是统计置信区间，本次校准也不保证每档都更准确，最终名额和并列以官方为准。",
        "lines": [
          {
            "medal": "gold",
            "solved": 6,
            "penalty": 800,
            "solved_range": [
              5,
              7
            ],
            "penalty_range": [
              450,
              1300
            ]
          },
          {
            "medal": "silver",
            "solved": 4,
            "penalty": 450,
            "solved_range": [
              3,
              5
            ],
            "penalty_range": [
              250,
              900
            ]
          },
          {
            "medal": "bronze",
            "solved": 3,
            "penalty": 400,
            "solved_range": [
              2,
              4
            ],
            "penalty_range": [
              250,
              550
            ]
          }
        ],
        "calibration": "使用 39 场同进度历史赛做嵌套留一校准：先在训练场次内估计预测偏差，再检验被留出的场次；金银铜题数命中分别为 18/39、22/39、22/39，题数命中时的罚时平均误差约 169/148/86 分钟。校准并非每档都有改善，以上回测不能视为本次预测的准确率。",
        "comparison": "金 6 题 / 900 分 → 6 题 / 800 分；银 4 题 / 550 分 → 4 题 / 450 分；铜 2 题 / 300 分 → 3 题 / 400 分。"
      },
      {
        "id": "calibration-20261108-1340",
        "title": "封榜期校准",
        "as_of": 1794116411,
        "elapsed_minutes": 250,
        "basis": "南京已于 13:30 封榜。本次 13:40 的公开成绩仍截止开赛 240 分钟，正式队金银铜边缘为 5 题 / 652 分、3 题 / 337 分、2 题 / 224 分。公开已有 84 支正式队达到 4 题、151 支达到 3 题；维持 6 / 4 / 3 题主判，重新校准罚时。119 个封榜未知题格仅作为提交信息，不视为通过。",
        "caveat": "封榜后的真实 AC 尚不可见，不能把当前公开线直接当作终榜。金线仍有 5–7 题分歧：按当前名额，若保持 5 题，边界罚时不会高于已公开的 652 分；表中约 700 分只对应 6 题主判。范围是历史误差与封榜场景参考，不是置信区间。",
        "lines": [
          {
            "medal": "gold",
            "solved": 6,
            "penalty": 700,
            "solved_range": [
              5,
              7
            ],
            "penalty_range": [
              500,
              1150
            ]
          },
          {
            "medal": "silver",
            "solved": 4,
            "penalty": 550,
            "solved_range": [
              3,
              5
            ],
            "penalty_range": [
              400,
              1000
            ]
          },
          {
            "medal": "bronze",
            "solved": 3,
            "penalty": 400,
            "solved_range": [
              2,
              4
            ],
            "penalty_range": [
              300,
              750
            ]
          }
        ],
        "calibration": "历史 39 场也按同样的四小时封榜回放，再做嵌套留一偏差校准；只使用封榜前过题分布及封榜后未知题格数量，不读取隐藏结果。金银铜题数命中为 17/39、24/39、24/39，命中题数时的罚时平均误差约 122/121/84 分钟。已验证：任意翻转历史封榜后的判题结果，都不改变输入特征；回测不代表本次预测的准确率。",
        "comparison": "金 6 题 / 800 分 → 6 题 / 700 分；银 4 题 / 450 分 → 4 题 / 550 分；铜 3 题 / 400 分 → 3 题 / 400 分。"
      }
    ],
    "results": [
      {
        "id": "results-20261108-nanjing-rolling",
        "title": "南京滚榜已知线",
        "status": "rolling",
        "as_of": 1794128843,
        "lines": [
          {
            "medal": "gold",
            "solved": 6,
            "penalty": 1022
          },
          {
            "medal": "silver",
            "solved": 4,
            "penalty": 745
          },
          {
            "medal": "bronze",
            "solved": 2,
            "penalty": 152
          }
        ],
        "basis": "南京正在滚榜。由用户提供的当前已知奖牌线：金线 6 题 1022 分、银线 4 题 745 分、铜线 2 题 152 分。",
        "caveat": "滚榜尚未完成，暂按当前已知结果记录，完整终榜公布后再核对。",
        "sources": []
      },
      {
        "id": "results-20261108-nanjing-final",
        "title": "南京解榜结果",
        "status": "final",
        "as_of": 1794152381,
        "lines": [
          {
            "medal": "gold",
            "solved": 6,
            "penalty": 1042,
            "rank": 33,
            "team": "各位对队名有什么想法",
            "team_id": "B0502"
          },
          {
            "medal": "silver",
            "solved": 4,
            "penalty": 745,
            "rank": 99,
            "team": "老大我们这样真的能骗到报销吗",
            "team_id": "A1409"
          },
          {
            "medal": "bronze",
            "solved": 2,
            "penalty": 152,
            "rank": 198,
            "team": "Teamname",
            "team_id": "B1204"
          }
        ],
        "basis": "南京已解榜。按官方正式队累计第 33 / 99 / 198 名核对，金线 6 题 1042 分、银线 4 题 745 分、铜线 2 题 152 分。",
        "caveat": "已对照官方完整公开提交与本站揭榜数据；金线由此前滚榜记录的 1022 分更新为 1042 分，银线和铜线不变。",
        "sources": [
          {
            "label": "南京官方终榜",
            "url": "https://board.xcpcio.com/icpc/51st/nanjing?group=official"
          }
        ]
      }
    ]
  },
  "7bcb89c88e6b1ecdf9a8": {
    "station": "leshan",
    "start": 1794099600.0,
    "as_of": 1794105332,
    "elapsed_minutes": 96,
    "lines": [
      {
        "medal": "gold",
        "solved": 7,
        "penalty": 900,
        "solved_range": [
          6,
          8
        ],
        "penalty_range": [
          700,
          1200
        ]
      },
      {
        "medal": "silver",
        "solved": 5,
        "penalty": 600,
        "solved_range": [
          4,
          6
        ],
        "penalty_range": [
          450,
          850
        ]
      },
      {
        "medal": "bronze",
        "solved": 4,
        "penalty": 450,
        "solved_range": [
          3,
          5
        ],
        "penalty_range": [
          250,
          700
        ]
      }
    ],
    "basis": "参考 20 场 CCPC 历史区域赛在相同进度的过题分布。当前有 300 支正式队，榜首 6 题，当前金银铜边缘为 4 / 3 / 2 题；最相近的 7 场历史对照最终铜线均为 4 题。",
    "caveat": "未揭晓题号仅按每队总过题数分析，不推断隐藏题目对应关系。后半程中档题的通过速度可能令金银线变化约 1 题；获奖名额以官方为准。",
    "sources": [
      {
        "label": "官方原榜",
        "url": "https://rank.iccpc.cn/r/6503f86d-8281-4d33-9da0-b41e6fff4726"
      },
      {
        "label": "历史公开数据",
        "url": "https://github.com/xcpcio/board-data"
      }
    ],
    "updates": [
      {
        "id": "calibration-20261108-1222",
        "title": "历史误差校准",
        "as_of": 1794111759,
        "elapsed_minutes": 203,
        "basis": "当前正式队金银铜边缘为 6 题 / 594 分、5 题 / 637 分、3 题 / 201 分。已有 35 支正式队达到 6 题、95 支达到 5 题、154 支达到 4 题；维持 7 / 5 / 4 题主判，重估各档罚时。只使用公开的每队总题数，不推断未揭晓题号。",
        "caveat": "银线仍有 5–6 题分歧：若保持 5 题，中心约 600 分，且当前已达到的 637 分是该题数的上界；若升到 6 题，应重新按约 1000 分估计，不能沿用 5 题罚时。历史范围并非统计置信区间，金线仍有约 1 题不确定性。",
        "lines": [
          {
            "medal": "gold",
            "solved": 7,
            "penalty": 850,
            "solved_range": [
              6,
              8
            ],
            "penalty_range": [
              650,
              1000
            ]
          },
          {
            "medal": "silver",
            "solved": 5,
            "penalty": 600,
            "solved_range": [
              5,
              6
            ],
            "penalty_range": [
              400,
              637
            ]
          },
          {
            "medal": "bronze",
            "solved": 4,
            "penalty": 400,
            "solved_range": [
              3,
              5
            ],
            "penalty_range": [
              150,
              700
            ]
          }
        ],
        "calibration": "使用 20 场同进度历史赛做嵌套留一校准：先在训练场次内估计预测偏差，再检验被留出的场次；金银铜题数命中分别为 6/20、15/20、14/20，题数命中时的罚时平均误差约 133/116/176 分钟。校准并非每档都有改善，以上回测不能视为本次预测的准确率。",
        "comparison": "金 7 题 / 900 分 → 7 题 / 850 分；银 5 题 / 600 分 → 5 题 / 600 分；铜 4 题 / 450 分 → 4 题 / 400 分。"
      },
      {
        "id": "calibration-20261108-1340",
        "title": "封榜期校准",
        "as_of": 1794116411,
        "elapsed_minutes": 280,
        "basis": "乐山已于 13:00 封榜。本次 13:40 的公开成绩仍截止开赛 240 分钟，正式队金银铜边缘为 6 题 / 562 分、5 题 / 566 分、4 题 / 625 分。铜线已公开达到上一版预测的 4 题；维持 7 / 5 / 4 题主判。282 个封榜未知题格不计作 AC，金线罚时上调，银线罚时下调。",
        "caveat": "按当前名额，银线若仍为 5 题，终榜罚时上界已收紧到 566 分，中心改为约 450 分；若升到 6 题，需另按约 1000 分估计。封榜结果未知，题数范围保留至少一题上行场景；这不是对隐藏提交的判定，也不是统计置信区间。",
        "lines": [
          {
            "medal": "gold",
            "solved": 7,
            "penalty": 1050,
            "solved_range": [
              6,
              8
            ],
            "penalty_range": [
              850,
              1200
            ]
          },
          {
            "medal": "silver",
            "solved": 5,
            "penalty": 450,
            "solved_range": [
              5,
              6
            ],
            "penalty_range": [
              350,
              566
            ]
          },
          {
            "medal": "bronze",
            "solved": 4,
            "penalty": 400,
            "solved_range": [
              4,
              5
            ],
            "penalty_range": [
              200,
              625
            ]
          }
        ],
        "calibration": "历史 20 场也按同样的四小时封榜回放，再做嵌套留一偏差校准；只使用封榜前过题分布及封榜后未知题格数量，不读取隐藏结果。金银铜题数命中为 11/20、16/20、15/20，命中题数时的罚时平均误差约 93/95/136 分钟。已验证：任意翻转历史封榜后的判题结果，都不改变输入特征；回测不代表本次预测的准确率。",
        "comparison": "金 7 题 / 850 分 → 7 题 / 1050 分；银 5 题 / 600 分 → 5 题 / 450 分；铜 4 题 / 400 分 → 4 题 / 400 分。"
      }
    ],
    "results": [
      {
        "id": "results-20261108-leshan",
        "title": "乐山解榜结果",
        "status": "final",
        "as_of": 1794128843,
        "lines": [
          {
            "medal": "gold",
            "solved": 7,
            "penalty": 783,
            "rank": 30,
            "team": "故障吉奇人",
            "team_id": "M28"
          },
          {
            "medal": "silver",
            "solved": 5,
            "penalty": 533,
            "rank": 90,
            "team": "Amore",
            "team_id": "B03"
          },
          {
            "medal": "bronze",
            "solved": 4,
            "penalty": 487,
            "rank": 180,
            "team": "不可以,总司令",
            "team_id": "J10"
          }
        ],
        "basis": "乐山已解榜。按官方正式队累计第 30 / 90 / 180 名核对，金线 7 题 783 分、银线 5 题 533 分、铜线 4 题 487 分。",
        "caveat": "来自已公开的官方解榜数据；银线处两队同为第 89 名、5 题 533 分。",
        "sources": [
          {
            "label": "乐山官方解榜",
            "url": "https://rank.iccpc.cn/r/6503f86d-8281-4d33-9da0-b41e6fff4726"
          }
        ]
      }
    ]
  },
  "a23393528a3eba908bba": {
    "station": "shenyang",
    "start": 1794704400.0,
    "as_of": 1794721350.624053,
    "elapsed_minutes": 283,
    "lines": [
      {
        "medal": "gold",
        "solved": 6,
        "penalty": 750,
        "solved_range": [
          6,
          7
        ],
        "penalty_range": [
          600,
          774.0
        ]
      },
      {
        "medal": "silver",
        "solved": 4,
        "penalty": 350,
        "solved_range": [
          4,
          5
        ],
        "penalty_range": [
          200,
          380.0
        ]
      },
      {
        "medal": "bronze",
        "solved": 3,
        "penalty": 250,
        "solved_range": [
          3,
          4
        ],
        "penalty_range": [
          100,
          272.0
        ]
      }
    ],
    "basis": "正式队当前金银铜累计名额为第 41 / 123 / 246 队，公开边界为 6 题 / 774 分、4 题 / 380 分、3 题 / 272 分；已有 45 队达到 6 题、75 队达到 5 题、187 队达到 4 题。公开成绩止于四小时封榜点；仅将封榜后的未知题格数量作为进度信息，不视为 AC。与同进度 ICPC 历史赛比较后，维持 6 / 4 / 3 题主判。使用 37 场同系列、同进度历史赛，以四小时封榜重放和 7 近邻比较，并做嵌套留一残差校准。金银铜题数命中分别为 18/37、22/37、21/37，命中题数时罚时平均绝对误差约 142 / 130 / 75 分钟。校准并非每档均改善；回测不是本次预测的准确率。",
    "caveat": "金线仍有 6–7 题、银线 4–5 题、铜线 3–4 题的分歧。若题数保持当前值，对应终榜罚时不会高于当前公开的 774 / 380 / 272 分；若题数上升，不能沿用表中的同题数罚时。 参考范围来自历史回测误差与封榜上行场景，不是统计置信区间；最终名额及并列以官方为准。",
    "sources": [
      {
        "label": "官方原榜",
        "url": "https://board.xcpcio.com/icpc/51st/shenyang?group=official"
      },
      {
        "label": "历史公开数据（固定版本）",
        "url": "https://github.com/xcpcio/board-data/tree/7d626ddad0b98e8f79ddca7072421cee0a9f00e8/data"
      }
    ],
    "updates": [],
    "results": [
      {
        "id": "results-20261115-shenyang-final",
        "title": "沈阳完整终榜",
        "status": "final",
        "as_of": 1794742309,
        "lines": [
          {
            "medal": "gold",
            "solved": 7,
            "penalty": 1166.0,
            "rank": 40,
            "team": "麒麟王的心脏",
            "team_id": "O08"
          },
          {
            "medal": "silver",
            "solved": 4,
            "penalty": 327.0,
            "rank": 120,
            "team": "scut resume",
            "team_id": "R03"
          },
          {
            "medal": "bronze",
            "solved": 3,
            "penalty": 221.0,
            "rank": 240,
            "team": "吃瓜群众",
            "team_id": "O05"
          }
        ],
        "basis": "沈阳已解榜。按官方正式队累计第 40 / 120 / 240 名核对，金银铜线依次为 7 题 1166.0 分、4 题 327.0 分、3 题 221.0 分。",
        "caveat": "完整公开提交已逐队核对，无封榜未知结果；并列名次与奖牌归属遵循官方榜单。",
        "sources": [
          {
            "label": "沈阳官方终榜",
            "url": "https://board.xcpcio.com/icpc/51st/shenyang?group=official"
          }
        ]
      }
    ]
  },
  "11e763cf3f051c201e4f": {
    "station": "jingzhou",
    "start": 1794706800.0,
    "as_of": 1794721350.7248979,
    "elapsed_minutes": 243,
    "lines": [
      {
        "medal": "gold",
        "solved": 6,
        "penalty": 850,
        "solved_range": [
          5,
          7
        ],
        "penalty_range": [
          650,
          1000
        ]
      },
      {
        "medal": "silver",
        "solved": 5,
        "penalty": 750,
        "solved_range": [
          4,
          6
        ],
        "penalty_range": [
          600,
          950
        ]
      },
      {
        "medal": "bronze",
        "solved": 4,
        "penalty": 850,
        "solved_range": [
          3,
          5
        ],
        "penalty_range": [
          650,
          1150
        ]
      }
    ],
    "basis": "300 支正式队的金银铜累计名额为第 30 / 90 / 180 队，公开边界为 5 题 / 471 分、4 题 / 425 分、3 题 / 213 分；已有 21 队达到 6 题、51 队达到 5 题、118 队达到 4 题。虽已开启网站揭榜显示，源站四小时后的新提交仍标为未知；这些不计作 AC。与同进度 CCPC 历史赛比较，主判为 6 / 5 / 4 题；铜线升至 4 题仍依赖最后一小时中档题继续扩散。使用 17 场同系列、同进度历史赛，以四小时封榜重放和 7 近邻比较，并做嵌套留一残差校准。金银铜题数命中分别为 8/17、12/17、12/17，命中题数时罚时平均绝对误差约 111 / 96 / 174 分钟。校准并非每档均改善；回测不是本次预测的准确率。",
    "caveat": "金线仍有 5–7 题、银线 4–6 题、铜线 3–5 题的不确定性。若最终停留在当前 5 / 4 / 3 题，罚时上界分别是 471 / 425 / 213 分，不能套用表中 6 / 5 / 4 题的罚时。铜线历史罚时误差较大。 参考范围来自历史回测误差与封榜上行场景，不是统计置信区间；最终名额及并列以官方为准。",
    "sources": [
      {
        "label": "官方原榜",
        "url": "https://rank.iccpc.cn/r/a2a73311-951a-498c-b5f1-2e6bcc81de36"
      },
      {
        "label": "历史公开数据（固定版本）",
        "url": "https://github.com/xcpcio/board-data/tree/7d626ddad0b98e8f79ddca7072421cee0a9f00e8/data"
      }
    ],
    "updates": [],
    "results": [
      {
        "id": "results-20261115-jingzhou-final",
        "title": "荆州完整终榜",
        "status": "final",
        "as_of": 1794742309,
        "lines": [
          {
            "medal": "gold",
            "solved": 6,
            "penalty": 607,
            "rank": 29,
            "team": "是啊，开什么？",
            "team_id": "B72"
          },
          {
            "medal": "silver",
            "solved": 4,
            "penalty": 304,
            "rank": 90,
            "team": "借点钱充鸣潮呗",
            "team_id": "B65"
          },
          {
            "medal": "bronze",
            "solved": 3,
            "penalty": 169,
            "rank": 179,
            "team": "旧梦新章",
            "team_id": "C03"
          }
        ],
        "basis": "荆州已解榜。按官方正式队累计第 30 / 90 / 180 名核对，金银铜线依次为 6 题 607 分、4 题 304 分、3 题 169 分。",
        "caveat": "完整公开提交已逐队核对，无封榜未知结果；并列名次与奖牌归属遵循官方榜单。",
        "sources": [
          {
            "label": "荆州官方终榜",
            "url": "https://rank.iccpc.cn/r/a2a73311-951a-498c-b5f1-2e6bcc81de36"
          }
        ]
      }
    ]
  }
};
