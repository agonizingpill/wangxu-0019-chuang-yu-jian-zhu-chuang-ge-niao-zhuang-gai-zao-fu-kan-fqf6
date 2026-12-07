# 窗羽 · 建筑窗格鸟撞改造复勘

兰渡图书馆物业组有 2 名设施主管、3 名巡查员和一组外聘档案审计员。巡查员用 `东楼鸟撞路线表.csv` 记编号和发现数，物业用工单系统记录防撞贴膜和完工回执。跨日未填的巡查行容易被当成零事故，反射强的窗格无法按同等巡查工作量比较，施工前后天气不同也会影响人工复勘。窗羽接收分窗测量、巡查证据和施工回执，输出改造前的排查建议及带原始路线编号的复勘证据。演示数据由合成观测构成，输出服务于馆内排查。

## 快速启动

```bash
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://localhost:18438/health
```

- HTTP 网关 18438、FastAPI 19438、PostgreSQL 17938。接口定义在 `/openapi.json`。
- 五服务使用 Nginx、FastAPI、Python worker、PostgreSQL、Redis，模型使用 scikit-learn。网关只提供 API 代理。
- 源码由 `backend/domain/` 的业务模块、`backend/migrations/` 的事实表和 `backend/core/` 的平台接口组成。
- 完成 Compose 数据库和 Redis 配置后，本地可安装 `backend/requirements.txt`，设置 `DATABASE_URL`、`REDIS_URL`、`PROJECT_ID`、`JWT_SECRET`，从 `backend` 分别运行 `uvicorn main:app` 及 `python -m core.queue_worker`。非演示部署使用独立密码并关闭 `SEED_DEMO`。
- 演示播种提供兰渡图书馆东楼、3 块窗格、270 条参考巡查及 3 个演示账号。自然键保持幂等，用户完成的巡查不受重复播种影响。
- 采用 MIT License。

| 角色 | 演示账号 / 密码 | 工作入口 |
|---|---|---|
| 主管 | `admin / admin-wangxu-demo` | 登记建筑、录入参考样本、独立签署复勘 |
| 巡查员 | `operator / operator-wangxu-demo` | 测量窗格、录巡测、申请筛查、选择对照窗并登记实际安装 |
| 审计员 | `viewer / viewer-wangxu-demo` | 核对路线、在场证据、模型快照和已签报告 |

登录后在 API 请求头提供 JWT Bearer。写操作按角色授权并入审计日志。业务日以建筑时区计算，输入日期用 ISO 格式。

## 示例剧本

1. 08:00 登记兰渡图书馆东楼 `LAN-EAST`，使用已有的东面镜面窗 `LAN-E13`（反射 0.76、3.7 平方米），与同外立面窗 `LAN-E14`（反射 0.73、3.9 平方米）比较。
2. 08:20 为 E13 提交每期搜索 360 分钟的风险估计。worker 在 270 条参考巡查上拟合，返回预测观察数和归一化指标。
3. 09:00 创建外侧图案改造单。对照窗必须同楼同向、同材质，反射差不超过 0.20 且面积比例至少 75%。
4. 施工前 21 天内分别完成三个不同日期的路线轮次。每个轮次对两块窗各巡查 20 分钟并完整覆盖，观察零起也显式填 0。
5. 施工当日 15:30 填实际施工日和 `LAN-INSTALL-13` 回执号。没有安装记录时禁止签复勘。
6. 施工后 21 天内在对应时段和天气下复查两窗。只补目标窗、漏查相邻的 E14 时，复勘拒绝并提示需要至少三组配对巡查日。
7. 17:05 追加缺失对照记录后，设施主管对完整覆盖的路线执行复勘签署。交接材料包含改造单、每个前后轮次及两组观察率。
8. 次日审计员核对 `GET /retrofits/{code}/follow-up`，复查处理为 `close_out` 或 `follow_up`，同一改造单只保留一张已签报告。

## 互为对照的串行排队（东楼 E13 / E14）

东楼 `LAN-E13` 与 `LAN-E14` 互为对照：E13 的改造单只以 E14 为空白对照，E14 的改造单只以 E13 为对照。两张单在同一轮工作中同时提交时都允许登记（`POST /buildings/{code}/retrofits` 均返回 201），但对称交叉的两张单构成一个对照配对，不能同时占用对方的对照评估槽位：

- 排队按登记顺序（`opened_at, code`）确定轮转位置：位置最靠前且未签署的单为 `active`，持有对照轮转；另一张为 `waiting`，`reason` 与 `reason_code=waiting_peer_turn` 写明它在等待哪张配对单。E13 施工前巡查已够三组、E14 还差一组时，现场自然先签 E13。
- 签署口执行轮转闸门：`POST /retrofits/{code}/follow-up` 遇到仍为 `waiting` 的配对单返回 409 并附带排队原因；先签完的一张落 `completed`，同一事务内把下一张推进为 `active` 并写入 `queue_advanced` 事件。
- 轮到下一张时（查询排队视图、触发重查或签署时）在建筑行锁内重查其对照窗当前状态：若对照窗已被配对单施工（如 E14 的对照 E13 已由 `RETRO-E13` 安装并签署），排队原因变为 `turn_active_control_retrofitted`，并记录 `control_rechecked` / `control_retrofitted` 事件与结构化 `control_recheck`。
- 已签复勘不可回改：`followup_reports` 新增 `control_pane` 与 `control_snapshot`，签署时把对照窗属性、当时的对照改造重查结果和全部配对日冻结进报告；之后排队推进或对照状态变化都不影响已签报告，`GET /retrofits/{code}/follow-up` 原样返回快照。
- 登记期的冲突口径保持严格：同一目标窗重复登记、新对照窗已施工、或非对称的窗格交叉占用仍返回 409；只有 E13↔E14 式的对称互换放行进入排队。

回查接口（任意登录角色可读，重查触发需 operator/admin）：

- `GET /retrofits/{code}/queue`（别名 `GET /retrofits/{code}/control-queue`）：返回 `queue_state`、`reason`/`queue_reason`、`position`、`peer_order_code`、`current_control`（含 `retrofit_status` 与对应改造单）、`control_recheck` 和本单事件流。
- `GET /retrofits/{code}/track`：一次返回订单当前状态、排队原因、当前对照和 `follow_up_result`（处置、效应、签署人、配对日），供两张单对照回查。
- `GET /retrofits/{code}/queue/events`：返回整个配对的排队/轮转/重查/签署事件时间线。
- `GET /buildings/{code}/control-queue`：列出该建筑全部互为对照配对及两张单的排队视图。
- `POST /retrofits/{code}/queue/recheck`：显式触发一次对照重查与队列对账。
- `GET /retrofits/{code}` 的响应内嵌 `queue`、`queue_state`、`queue_reason`；迁移 `050_mutual_control_queue.sql` 建立 `control_queue_pairs/items/events` 三张表与报告快照列。

## 模型和复勘口径

训练特征为窗格反射率、绿植距离、计划巡查分钟数及玻璃材质独热编码。Poisson 损失的直方图梯度提升估计预期观察数，约束反射率及巡查量单调递增、距离单调递减。请求时间应在相同材质的历史巡查时长范围内。各类别至少 8 例、总体至少 48 例。样本按记录号排序并记录 SHA-256。观察率为预计次数除以分钟再乘 100，达到每 100 分钟 0.50 起列为优先排查。

同轮两窗须各覆盖至少 50%，有效分钟数为巡查分钟乘覆盖比例，各至少 12 分钟。施工当天剔除。跨前后窗口的配对要求对应时段与天气一致，且目标和对照的有效工作量分别相差不超过较大值的 25%。确定性最大匹配选出尽量多的配对巡查日，每天最多贡献一个时段，优先选有效覆盖较高的轮次。每侧须包含至少 3 个不同巡查日，目标和对照各累计至少 60 个有效分钟。签署报告计算目标前后观察率差减去对照前后观察率差，负值为 `close_out`，其余为 `follow_up`。

玻璃材质和朝向枚举见 `catalog.py` 与馆窗迁移。巡查时段与天气见 `patrols.py` 和巡查迁移。措施枚举见 `retrofits.py` 与改造迁移。改造单状态 `planned`、`installed`、`certified` 由安装回执和签署结果导出。安装登记人与复勘签署人独立。建筑行锁协调巡查录入、安装证据和签署以固定报告当时的覆盖范围。

## 目录结构

```text
├── backend/                    FastAPI 应用、业务处理和后台任务
│   ├── main.py                 应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile              构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt        Python 依赖清单
│   ├── core/                   运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py           读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py      登录和身份查询接口
│   │   ├── jobs.py             后台任务入队与状态查询
│   │   └── queue_worker.py     从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                 窗格巡查、鸟撞风险筛查、防撞改造与复勘
│   │   ├── routes.py           业务 API 的路由入口
│   │   ├── patrols.py          保存鸟撞巡查及实际观测
│   │   ├── risk_model.py       计算分窗鸟撞风险建议
│   │   ├── matched_patrols.py  匹配可对照的改造前后巡查记录
│   │   ├── control_queue.py    互为对照改造单的串行排队、轮转重查与签字快照
│   │   ├── queue_routes.py     排队原因、当前对照与复勘结果的回查接口
│   │   ├── reports.py          汇总改造复勘及原始巡查证据
│   │   ├── tasks.py            为 worker 注册本项目的异步任务
│   │   └── seed.py             准备业务演示数据
│   ├── migrations/             按编号执行的 PostgreSQL 迁移，覆盖窗格、巡查证据、风险筛查、改造复勘与对照排队
│   │   └── 001_core.sql        创建账号、审计事件和任务队列表
│   │   └── 050_mutual_control_queue.sql  互为对照排队配对/队列项/事件与报告对照快照
│   └── scripts/                演示环境初始化命令
│       └── seed_demo.py        初始化演示账号并导入业务样例
├── gateway/                    Nginx 网关配置
│   └── default.conf            转发 HTTP 请求到 API，并限制登录频率
├── .env.example                本地启动所需的环境变量示例
└── docker-compose.yml          编排网关、API、worker、PostgreSQL 与 Redis
```
