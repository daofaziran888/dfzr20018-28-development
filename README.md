# 中药材种植溯源管理平台

种植户、质检员和采购商协作管理中药材从种源选育、田间管理、采收加工到流通溯源的全链条数据，确保每批药材可追溯至具体地块与农事操作。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/ReturnClaimView.vue   退件认领单专用核查工作台
│   ├── src/data/modules.ts              19个业务模块配置
│   ├── src/api/              统一请求封装（含 claim.ts 认领单接口）
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/claim.py     退件认领单工作台/证据/核定/消费/结算接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/return_claim.py  候选核查、唯一证据核定与幂等实退
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 种源管理 | `seed_source` | 种源档案 | 品种名称、种源产地、供应单位 |
| 地块台账 | `plot` | 种植地块 | 地块编号、面积亩数、土壤类型 |
| 农事记录 | `cultivation` | 农事台账 | 操作类型、操作日期、使用农资 |
| 农药施用 | `pesticide` | 施药记录 | 农药名称、稀释倍数、施用面积 |
| 施肥管理 | `fertilizer` | 施肥记录 | 肥料名称、施用量、施用方式 |
| 灌溉排涝 | `irrigation` | 灌溉记录 | 灌溉方式、用水量、灌溉时段 |
| 生长观测 | `growth` | 观测记录 | 观测日期、株高厘米、叶片数 |
| 采收记录 | `harvest` | 采收批次 | 采收日期、采收部位、鲜重公斤 |
| 产地加工 | `processing` | 加工记录 | 加工方法、加工日期、成品名称 |
| 质量检测 | `quality_test` | 检测报告 | 检测项目、检测标准、检测结果 |
| 仓储管理 | `warehouse` | 入库记录 | 批次编号、入库数量、仓储条件 |
| 溯源码 | `trace_code` | 溯源码 | 溯源码号、关联批次、生成日期 |
| 认证管理 | `certification` | 认证档案 | 认证类型、认证机构、发证日期 |
| 采购订单 | `purchase` | 订单 | 采购商、药材品种、订购数量 |
| 出库发运 | `shipment` | 发运单 | 发运批次、承运单位、发运日期 |
| 退货处理 | `return_order` | 退货单 | 退货原因、退货数量、申请日期 |
| 退件认领单 | `return_claim` | 退件认领单 | 模糊箱码、品名货重、候选发运单、签收证据、核定归属、实退登记 |
| 行情监测 | `price_trend` | 行情数据 | 药材品种、市场报价、报价日期 |
| 产量年报 | `annual_output` | 年报统计 | 统计年度、总产量公斤、平均亩产 |

## 约定

- 除`退件认领单`使用专用的`frontend/src/views/ReturnClaimView.vue`外，其余模块共享`frontend/src/views/WorkbenchView.vue`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 退件认领单（`return_claim`）业务规则

外箱登记号（箱码）模糊时，退货处理无法直接把实物核回发运单，因此新增独立的**退件认领单**聚合，状态机为：

```text
待认领 ──提交待核──▶ 待核 ──签收证明唯一匹配且无冲突──▶ 已核定 ──办理退回──▶ 已办退回
   │                  │  ▲                              │
   │                  │  └─ 补证与原申请冲突：待人工重新确认（到场员工人工确认）
   ├─无候选──────────▶ 无候选（保留原退货原因，记录原因）
   └─收回待核─────────▶ 已收回（缺发运编号等，不向任何订单扣减）
```

关键不变量（实现在 `app/services/return_claim.py`）：

1. 登记时按「品名 + 货重」扫描**已确认发运**的外箱清单生成候选；没有候选或证据核查失败都写入原因，且**原退货原因永不改写**。
2. 两张同品名同货重的候选只构成歧义，系统**绝不自动任选**；核定必须有能把实物唯一核回候选的证据（签收证明上的独有箱号与外箱清单精确一致），人工确认同样校验该证据。
3. 原候选快照（`候选列表`/`候选快照`/`认领申请.申请候选`）与最终核定的`最终关联发运单`/`核定信息`都保存在认领单上，`GET /api/return_claim/{id}` 与 `GET /api/return_claim/{id}/detail` 均可查。
4. 司机补证的唯一箱号与原待核申请候选不一致时，置`接续状态=待人工重新确认`并生成复核任务；退货工作台（`GET /api/return_claim/workbench`）从原申请上区分`已自动接续`与`须到场员工依据新材料重新确认`。
5. `办理退回`/`确认实际退回`/`补记实退`/`消费认领单`/`重新确认` 与出库发运侧 `POST /api/shipment/{id}/actions {action:"消费退件认领单", values:{认领单:"CLAIM-xxx"}}` 统一走同一幂等消费：同一认领单的`实退记录`只有一条，重复确认只回读原记录，不重复扣减；同时在发运单`退件实退记录`同事务补记。
6. 采购可结算数量 `GET /api/purchase/settlement`（及 `/api/purchase/{登记编号}/settlement`）只统计`已核定/已办退回`归属的退量；待核、候选未核定、无候选、已收回仅列入`未承认归属明细`。采购订单页也内嵌同一口径的结算面板。

常用接口：

```bash
# 登记模糊箱码的待认领退件（创建后自动匹配候选）
curl -X POST http://127.0.0.1:8000/api/return_claim \
  -H 'Content-Type: application/json' \
  -d '{"values":{"退货原因":"…","药材品种":"党参片","货重公斤":"12","外箱登记号":"箱码模糊"}}'

# 通用动作（values 携带候选/箱号/确认人/实退数量）
curl -X POST http://127.0.0.1:8000/api/return_claim/1/actions \
  -H 'Content-Type: application/json' \
  -d '{"action":"司机补证","values":{"箱号":"BX-DS-1129-12","提交人":"司机"}}'

# 工作台聚合 / 采购结算
curl http://127.0.0.1:8000/api/return_claim/workbench
curl http://127.0.0.1:8000/api/purchase/settlement
```

种子数据内置题目场景：`CLAIM-001`（党参片 12kg 模糊箱码，候选 `SHIP-004/BX-DS-1128-07` 与 `SHIP-005/BX-DS-1129-12` 品名货重相同，原认领者李铁柱的待核申请指向 SHIP-004，退货负责人离线）、`CLAIM-002`（枸杞子无候选，保留原因）、`CLAIM-003`（当归须缺发运编号已收回，未扣减）。兼容模块键 `return_claim_order`、`claim_order`、`claim` 与退货处理下的 `/api/return_order/claims` 入口指向同一聚合。
