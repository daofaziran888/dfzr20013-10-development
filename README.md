# 婚庆策划执行平台

策划师、新人、供应商三方协作完成婚礼方案的提案设计、预算审核、流程编排和现场执行调度，确保每个环节按时落地。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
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
| 婚礼方案 | `proposal` | 方案书 | 婚礼主题、场地类型、宾客规模 |
| 场地面审 | `venue` | 场地记录 | 场地名称、可用档期、容纳人数 |
| 供应商报价 | `vendor_quote` | 报价单 | 供应商名称、服务品类、单价明细 |
| 流程彩排 | `runway` | 彩排记录 | 彩排日期、参与人员、环节时长 |
| 费用管控 | `cost_control` | 支出记录 | 费用项目、预算额度、实际支出 |
| 宾客名册 | `guest_list` | 宾客信息 | 宾客姓名、关系分类、席位安排 |
| 仪式流程 | `ceremony_flow` | 流程环节 | 环节名称、预定时间、负责人选 |
| 餐饮桌次 | `catering` | 宴席方案 | 菜单套餐、桌数安排、忌口清单 |
| 布置工程 | `decoration` | 布置方案 | 设计效果、材料清单、搭建日期 |
| 礼服试穿 | `dress_fitting` | 试穿记录 | 礼服款式、尺码修改、试穿日期 |
| 妆发造型 | `makeup` | 造型方案 | 化妆师、发型设计、试妆日期 |
| 摄影录像 | `photo_video` | 拍摄计划 | 摄影师、拍摄清单、取景地点 |
| 演出节目 | `entertainment` | 节目单 | 节目类型、表演时长、演员名单 |
| 婚车调度 | `transport` | 车辆安排 | 车辆型号、司机安排、接送路线 |
| 应急预案 | `emergency` | 应急方案 | 风险场景、备选方案、联系人 |
| 排期统筹 | `rehearsal_schedule` | 时间节点 | 任务名称、开始时间、截止时间 |
| 合同管理 | `contract` | 服务合同 | 签约方、服务内容、合同金额 |
| 履约分项 | `contract_item` | 履约分项 | 分项编号、分项金额、验收状态、验收资料 |
| 尾款放行 | `retention_release` | 尾款放行凭单 | 放行凭单号、本次放行金额、未入账金额 |
| 付款入账 | `retention_payment` | 付款入账记录 | 付款单号、放行凭单号、已到账金额、入账分项 |
| 操作留痕 | `retention_audit` | 操作留痕 | 合同编号、操作、原认定、新认定 |
| 善后收尾 | `post_wedding` | 收尾记录 | 归还事项、结算金额、完成日期、合同编号 |

## 保留款结案

合同金额按 `contract_item` 逐条分项履约，每个分项独立验收、独立计价：

1. **验收/补验/退回**：`验收通过`、`补验认定`、`验收退回` 只改未结算分项的验收认定。
   返工未过的分项保留已付金额，未付部分在补验通过后恢复放行；扣款通过 `认定金额` 调整分项金额。
2. **尾款放行**：`post_wedding` 的「办理尾款」或 `retention_release` 登记，只按当前验收通过
   且有签收凭据的分项生成凭单，在途凭单金额会被扣除，避免同一笔余额重复放行。
3. **付款请求**：必须关联本次尾款放行凭单（`post_wedding` 的「完成结算」会自动带出本次凭单），
   支付金额不超过凭单剩余额度和验收通过分项未付余额的较小值。
4. **到账入账**：按实际到账金额逐个分项扣减，付款失败或部分到账时凭单恢复为待支付，
   未入账部分留到下一次；同一回执号只入账一次。分项付清时把当时使用的验收资料、金额、
   签收凭据固定为结算凭据，后续补验不能改写。
5. **结案**：全部付清、分项都已结算后，才能执行「结案」/「保留款结案」。

查询接口：

- `GET /api/contract/{id}/balance`：合同分项、已付、未付、可放行、已结算、凭单和付款记录。
- `GET /api/retention_release/{放行凭单号}/voucher`：费用凭单，含当次能付金额和验收认定变化。
- `GET /api/post_wedding/{id}/settlement`：本次入账分项、以前到账记录和剩余分项。


## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
