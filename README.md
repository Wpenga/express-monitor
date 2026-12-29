# express-monitor · 多单号快递轨迹监控

本地运行的多单号快递轨迹监控工具：后台 Python 定时抓取轨迹 → 生成单文件监控网页（时间线 + 地图 + 耗时统计）→ 按订单配置把更新推送到企业微信 Webhook，通知文案支持自定义模板。

## 功能特性

- **多单号监控**：网页里新增 / 编辑 / 删除 / 排序查看，每个单号可单独备注、绑定通知群、开关监控。
- **轨迹抓取**：调用快递100 实时查询接口，**免 Key 免费额度优先，失败才回退到自己的 API Key**，尽量不消耗配额；支持「Key 查询」按钮手动强制走 Key。
- **时间线看板**：左侧时间栏（时间 + 周几 + 日期）、中间时间轴、右侧进度描述，最新节点高亮；卡片直接显示寄出日期、已寄出天数、签收后全程总耗时。
- **轨迹地图**：腾讯地图 GL 真实底图（GCJ-02）标注轨迹城市 + 连线；未配置 Key 且不在预览环境时自动退化为离线轨迹示意图（`t.places` 城市坐标链）。
- **自动更新**：两种方式可选——按周期间隔（整点对齐，如每 6 小时的第 0 分 → 每天 00:00、06:00、12:00、18:00；间隔小时建议取 24 的约数）或每天固定时刻（可填多个，如 03:00、09:00、18:00）；手动刷新不改变排期；配额耗尽自动退避到次日 00:10；网页不需要一直开着。
- **企业微信通知**：支持多个 Webhook 地址、按单号指定推送群；**每个 Webhook 可单独设置触发条件**（轨迹变化 / 进入派送 / 已签收，可多选），阶段类条件按「单号 + 该群」各只触发一次。
- **通知模板**：内联企业微信 Markdown 模板 + 变量替换，网页里可预览、恢复默认、按当前模板测试发送。
- **配额估算**：按「账户总配额 − 本地累计 Key 成功调用数」估算剩余次数并展示在页面。
- **管理员登录**：未登录为只读模式（仅查看），登录后才能新增 / 编辑 / 删除单号、刷新轨迹、发送通知以及修改通知与自动更新设置；登录后在概览大屏的每张卡片上「复制」左侧也会出现「编辑」按钮；写接口在服务端校验会话令牌。

## 目录结构

```
express-monitor/
├── monitor_core.py        # 核心：配置/抓取/解析/通知/模板渲染/网页生成
├── server.py              # HTTP API + 定时调度线程（默认 127.0.0.1:8767，可用环境变量改）
├── update.py              # 命令行一次性刷新全部启用单号（可配系统计划任务）
├── docker-compose.yml     # Docker 部署文件（python:3.12-alpine，一条命令上线）
├── start.bat              # Windows 本地一键启动（自动停旧进程/开浏览器；支持 build、dev）
├── .env.example           # 环境变量示例（复制为 .env 填快递100 API Key，不入库）
├── assets/theme.css       # Astryx 主题 CSS 内置副本（大屏页面内联用，部署无需 node_modules）
├── web/                   # Vite + React 管理端源码（#/overview、#/orders、#/notify、#/schedule）
├── dist/                  # 前端构建产物（已随仓库提交，容器直接托管）
├── vite.config.js         # 前端构建配置：构建产物输出到 dist/
├── set_password.py        # 命令行重置管理员密码（写入 PBKDF2 哈希）
├── template.html          # 概览大屏 HTML 模板（/overview 由 core.write_html 生成）
├── config.example.json    # 配置示例（复制为 config.json 后修改）
├── package.json           # 前端与 Astryx 依赖（仅改前端时需要 npm install / npm run build）
└── data/                  # 运行数据（本地与 Docker 统一，已 gitignore；容器里挂载为 /app/data）
    ├── config.json        # 真实配置：单号、手机尾号、Webhook Key、管理员密码哈希
    ├── traces.json        # 各单号最新轨迹与历史快照
    ├── usage.json         # 每日调用统计（免 Key 次数 / Key 消耗）
    ├── history.json       # 轨迹变更记录
    └── express-monitor.html  # 生成的概览大屏单文件页（/overview 使用）
```

## 环境要求

- **Python 3.10+**（仅标准库，无需 pip 安装）
- **Node.js 18+**（仅修改前端页面时需要；主题 CSS 已内置在 `assets/theme.css`，`dist/` 已随仓库提交）
- 可访问外网：快递100 API、企业微信 Webhook、腾讯地图 JS（地图部分）
- 快递100 的 API Key 用环境变量 `KUAIDI100_API_KEY`（Docker 部署和 Windows `start.bat` 都会自动读取同目录 `.env`）；本地未设置时回退读取 `kuaidi100-skill/config.json` 里的 `apiKey`（见下方「快递100 接入」）

## Docker 部署（上线推荐）

`docker-compose.yml` 与参考项目一致：直接用 `python:3.12-alpine` 官方镜像，不构建镜像、不装依赖，代码只读挂载，运行数据单独放 `./data` 持久化。

### 第一次部署

1. 把项目传到服务器（`git clone` 或拷贝目录均可；拷贝时建议排除 `node_modules/`、`backup/`、`.env`）。本地运行数据统一在 `data/`，要沿用就直接把本机 `data/` 整个带过去；`dist/`、`assets/theme.css` 已随仓库提交，不用在服务器上装 Node。
2. （可选）沿用本机现有配置、单号、Webhook、管理员密码：确认服务器上有 `data/config.json`（从本机 `data/config.json` 复制即可；想保留历史轨迹/配额统计再把 `traces.json`、`usage.json`、`history.json` 一并放进 `data/`）。没有 `config.json` 就是全新部署，启动后用命令设置管理员密码（见第 4 步）。
3. 填快递100 API Key（可选，不填只走免 Key 免费额度）：
   ```bash
   cp .env.example .env
   # 编辑 .env，把 KUAIDI100_API_KEY=你的Key 填上
   ```
4. 启动：
   ```bash
   docker compose up -d
   docker compose ps        # 等 STATUS 显示 healthy
   ```
   全新部署还没设管理员密码时，执行（把 `新密码` 换成至少 6 位的密码，可加第二个参数改用户名）：
   ```bash
   docker compose exec express-monitor python3 /app/set_password.py 新密码
   ```
5. 浏览器访问 `http://服务器IP:8767`（管理端 `#/overview`，大屏 `/overview`），用 `admin` + 你的密码登录。公网访问建议套 Nginx/Caddy 反代 HTTPS，并只放行需要的端口。

### 日常运维

```bash
docker compose logs -f              # 看日志
docker compose restart              # 重启
git pull && docker compose restart  # 更新代码
docker compose down                 # 停止（data/ 数据保留）
```

- **数据持久化**：`config.json`、`traces.json`、`usage.json`、`history.json`、大屏 HTML 全部写在宿主机 `./data/`，重建容器不丢；备份 `data/` 目录即可。
- **时区**：代码内固定按北京时间（UTC+8）计算，不依赖镜像是否带 tzdata；自动更新按 `config.json` 里的 `schedule` 运行，容器不需要开着网页。
- **本地开发/裸机运行**方式见下方「快速开始」。

## 快速开始

**Windows 直接双击 `start.bat`** 即可本地运行（会先停掉占用 8767 的旧服务，等端口就绪后自动打开浏览器）：

- `start.bat`：启动后端 + 当前 `dist/` 管理端，日志直接显示在窗口里，关闭窗口即停止。
- `start.bat build`：先 `npm run build` 重新构建前端再启动（改过 `web/` 源码后使用）。
- `start.bat dev`：后端 8767 + Vite 开发服务器 5173 热更新调试（前端改动实时生效；需先 `npm install`）。
- 同目录有 `.env` 时 `start.bat` 会自动读取（例如 `KUAIDI100_API_KEY=你的key`，每行 `KEY=VALUE`，`#` 开头为注释）；已存在的系统/用户环境变量优先，`.env` 只补未设置的项。

手动运行方式如下：

```bash
# 1. 安装前端主题（可选但推荐，生成页面时会内联 node_modules 里的主题 CSS）
npm install

# 2. 准备配置（运行数据统一放 data/）
mkdir -p data
cp config.example.json data/config.json

# 3. 修改 monitor_core.py 里的 SKILL_DIR 指向你的 kuaidi100-skill 目录（见下节）

# 4. 构建前端管理端（生成 dist/）
npm run build

# 5. 启动本地服务（API + 静态页面 + 自动更新调度，默认 http://127.0.0.1:8767）
python server.py

# 6. 浏览器打开管理端
# http://127.0.0.1:8767/#/overview
```

登录管理员后即可在页面里操作：新增单号保存后立即抓取一次；设置 Webhook、通知条件、通知模板、自动更新频率。
前端开发时可另开终端 `npm run dev`（http://127.0.0.1:5173，/api 代理到 8767）。

一次性刷新（不启动常驻服务）：

```bash
python update.py
```

## 管理员登录与权限

- **登录入口**：左下角「管理员登录」按钮，或各页面右上角的「管理员登录」按钮；登录后同一位置可「账号 / 改密」「退出登录」。
- **初始账号**：`admin`，初始密码 `admin123`（已写入本地 `config.json` 的 PBKDF2 哈希）。**首次登录后请立刻在「账号 / 改密」里修改密码**；忘记密码可运行 `python set_password.py 新密码` 重置（服务无需重启即可用新密码登录）。
- **只读模式**：未登录或会话过期时，概览 / 单号管理 / 通知设置 / 自动更新与设置全部只读——编辑、新增、删除、更新轨迹、Key 查询、发送通知、保存设置等按钮均被禁用，页面副标题标注「只读模式」。只读状态下 `/api/state` 还会隐藏 Webhook Key 与地图 Key 明文。
- **服务端强制鉴权**：`/api/config`、`/api/refresh`、`/api/notify`、`/api/notify/template`、`/api/webhook/test`、`/api/auth/password` 必须携带 `Authorization: Bearer <token>`，否则返回 `401 {"ok": false, "need_login": true}`；仅在浏览器前端隐藏按钮并不构成防护。
- **会话机制**：登录成功由服务端签发随机 token（内存会话，默认 12 小时，`admin.session_hours` 可调），浏览器存于 `localStorage`；退出登录或服务重启后 token 失效。修改密码会使其他设备的会话立即失效。
- **密码存储**：`config.json` 的 `admin.password_hash` 为 `pbkdf2_sha256$轮数$盐$摘要`，不保存明文；`/api/state` 与配置保存接口都不会返回该字段，保存配置时也会自动沿用磁盘中的 `admin` 信息。

## 快递100 接入

轨迹查询走快递100 的实时查询接口：

```
GET https://api.kuaidi100.com/stdio/queryTrace?key=<免Key填 null | 你的apiKey>&kuaidiNum=<单号>&phone=<顺丰收/寄件人手机号后4位>
```

- `monitor_core.py` 获取 API Key 的顺序：环境变量 `KUAIDI100_API_KEY`（Docker 部署写在 `.env`，Windows `start.bat` 也会自动读取 `.env`）→ `SKILL_DIR` 下的 `config.json`（默认 `C:\Users\wzp\.workbuddy\skills\kuaidi100-skill`，可用环境变量 `KUAIDI100_SKILL_DIR` 覆盖；仅本机方便时用）。
- 未配置 apiKey 时只能走免 Key 免费额度（`key=null`），额度用尽后当日就无法查询。
- **顺丰（shunfeng）必须带手机号后 4 位**（对应配置里的 `phone`），不带会返回参数错误；后 4 位与顺丰侧登记号码不一致或快件未揽收时返回「查询无结果」。
- 接口**不提供剩余次数查询**，页面显示的「剩余 Key 配额」是估算值：`quota.total − usage.total_calls`（总配额默认 100，可在配置或自动更新设置里修改，以快递100 官网控制台「账户余量」为准）。

## 配置说明（config.json）

字段示例见 [`config.example.json`](./config.example.json)，主要字段：

| 字段 | 说明 |
| --- | --- |
| `webhooks[]` | 通知群列表：`{ "id", "name", "url" }`；`url` 为企业微信机器人 Webhook 地址（`https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...`） |
| `orders[]` | 监控单号：`number` 单号、`company` 快递公司编码（顺丰 `shunfeng`）、`phone` 收/寄件人手机尾号、`note` 备注、`webhook_ids` 绑定推送的群 id 列表、`enabled` 是否参与自动抓取 |
| `default_phone` | 新增单号时手机尾号的默认值（可留空，按需填写） |
| `webhooks[].conditions` | **每个通知群各自的触发条件**：`on_change` 轨迹变化、`on_delivering` 进入派送、`on_signed` 已签收（可多选；缺省时回退到全局 `notify_conditions`） |
| `notify_conditions` | 旧版全局触发条件，现仅作缺省回退（每个群已有自己的 `conditions` 后以群内配置为准） |
| `notify_template` | 企业微信 Markdown 通知模板，支持 `{{变量}}`；留空或删除则使用内置默认模板 |
| `schedule` | 自动更新：`enabled` 开关、`mode` 为 `interval`（按周期）或 `daily`（每天固定时刻）；`daily` 模式下 `times` 为每天触发时刻列表（`HH:MM` 数组，可多个，如 `["03:00","09:00","18:00"]`），`daily_time` 为旧单时刻字段（`times` 为空时生效，保存时也会写成 `times[0]`）；`interval` 模式下 `interval_hours` 为间隔小时（1–24）、`interval_minutes` 为每小时的第几分（0–59），按自然整点对齐（如 6 小时 + 第 0 分 → 00:00 / 06:00 / 12:00 / 18:00；建议小时取 24 的约数） |
| `quota` | 配额估算：`total` 账户总配额、`warn_below` 低配额提醒阈值、`stop_when_empty` 估算用尽后是否暂停用 Key（仍会先尝试免 Key） |
| `admin` | 管理员账号：`username`、`password_hash`（PBKDF2 哈希，勿手填明文）、`session_hours` 会话有效小时数 |
| `map_key` | 腾讯位置服务 JavaScript API GL 的 Key；只读访客获取到的配置中会脱敏 |
| `last_signature` / `notified_stages` | 程序内部状态（变化检测、阶段去重），无需手动修改 |

## 通知模板变量

模板用 `{{变量名}}` 占位，可用变量：

| 变量 | 含义 | 变量 | 含义 |
| --- | --- | --- | --- |
| `{{number}}` | 快递单号 | `{{note}}` | 备注 |
| `{{status}}` | 物流状态 | `{{origin}}` / `{{destination}}` | 起点 / 目的地 |
| `{{route}}` | 起点 → 目的地 | `{{ship_date}}` | 寄出日期 `YYYY-MM-DD` |
| `{{ship_time}}` | 寄出时间 `HH:MM` | `{{ship_datetime}}` | 寄出完整时间 |
| `{{ship_weekday}}` | 寄出星期（如 周四） | `{{ship_city}}` | 寄出城市（取首个节点 `[城市]`） |
| `{{ship_text}}` | 首个节点原文 | `{{signed}}` | 是否签收（是 / 否） |
| `{{signed_date}}` | 签收日期 | `{{signed_weekday}}` | 签收星期 |
| `{{duration}}` | 在途已耗时 / 全程总耗时 | `{{duration_label}}` | 耗时标签（在途已耗时 / 全程总耗时） |
| `{{duration_days}}` | 耗时整天数 | `{{total_days}}` | 全程共 N 天（寄出日至签收日，日历天） |
| `{{elapsed}}` | 从寄出到现在的历时 | `{{elapsed_days}}` | 已寄出天数（整日） |
| `{{elapsed_day_no}}` | 当前是第几天（从 1 起） | `{{delivered_line}}` | 签收时自动生成「送达」整行（未签收为空） |
| `{{latest_time}}` | 最新节点时间 | `{{latest_context}}` | 最新节点描述 |
| `{{latest_status}}` | 最新节点状态 | `{{triggers}}` | 本次触发条件 |
| `{{updated_at}}` | 本次更新时间 | `{{channel}}` | 本次数据来源（免费额度 / API Key） |

内置默认模板：

```markdown
### 快递轨迹更新 · {{number}}
> 备注：{{note}}
**寄出**：<font color="warning">{{ship_date}}（{{ship_weekday}}）{{ship_time}}</font> · 从 {{ship_city}}
**路线**：{{origin}} → {{destination}}
**状态**：<font color="info">{{status}}</font>
**最新节点**：<font color="warning">{{latest_time}}</font> {{latest_context}}
**已寄出**：{{elapsed}}（第 {{elapsed_day_no}} 天）
**{{duration_label}}**：{{duration}}{{delivered_line}}
**触发条件**：{{triggers}}
```

> 时间高亮：企业微信 Markdown 支持三种字体颜色 —— `<font color="info">`（绿色）、`<font color="comment">`（灰色）、`<font color="warning">`（橙红色，最接近红色）。默认模板把**寄出时间、最新节点时间、送达时间**用 `warning` 标出；`{{delivered_line}}` 自带 `<font color="warning">` 包裹。旧版默认模板会在加载配置时自动升级为新默认模板，手动改过的自定义模板保持不变。

## 本地 HTTP API（server.py）

服务只监听 `127.0.0.1:8767`：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/state` | 当前配置、轨迹、用量、配额、调度状态 |
| GET | `/api/health` | 健康检查与调度器状态 |
| POST | `/api/config` | 保存配置；可选 `renames: [{from, to}]` 在改单号时迁移轨迹/签名/阶段记录 |
| POST | `/api/refresh` | 手动抓取，请求体 `{ "numbers": ["SF..."], "force_key": false }`；`force_key: true` 跳过免 Key 直接用 API Key |
| POST | `/api/webhook/test` | 给指定 Webhook 发一条测试消息 `{ "name", "url" }` |
| POST | `/api/notify` | 按当前配置给某单号发一条通知 `{ "number" }` |
| POST | `/api/notify/preview` | 按模板渲染预览（用最新轨迹或示例数据，不发送）`{ "template", "number" }` |
| POST | `/api/notify/template` | 用指定模板向该单号绑定的群发一条测试通知 `{ "template", "number" }` |

## 运行机制与注意点

- **免 Key 优先**：每单先以 `key=null` 查询；失败（如每日免费额度耗尽）再回退到 `apiKey`。`usage.json` 分别统计免费调用与 Key 消耗，只有「走 Key 且查询成功」才计入配额消耗。
- **失败兜底**：抓取失败时保留上次有效轨迹并在页面顶部提示；免 Key 额度耗尽时调度退避到次日 00:10 再试。
- **通知去重**：轨迹内容签名变化才判定「轨迹变化」；派送 / 签收阶段按「单号 + Webhook」各只通知一次（`notified_stages[单号][webhook_id]`）；同一群同时命中多个条件时合并为一条并渲染该群自己的触发原因。
- **地图说明**：`config.json` 的 `map_enabled`（设置页「启用地图底图」开关，缺省开启）为总开关，关闭后即使填了 Key 也不下发、不加载底图，直接画离线轨迹示意图。底图优先用 `config.json` 的 `map_key`（腾讯位置服务 JavaScript API GL 的 Key，可在「自动更新与设置 → 地图底图」填写），前端直连官方 SDK 画真实底图；`map_key` 为空时，若在 WorkBuddy 预览环境里则由运行时把 `__WB_HTTP_PORT__` / `__WB_TMAP_SECRET__` 替换成 Key 代理；两者都不可用（或底图鉴权失败/超时）时自动退化为自绘轨迹示意图，时间线、统计、通知不受影响。
- **开机自启**：可自行用 Windows 计划任务 / 启动项脚本运行 `python server.py`；页面无需保持打开。
- **隐私与安全**：`data/`（含 `config.json` 的 Webhook Key、单号、手机尾号，以及 `traces.json`、`usage.json`、`express-monitor.html`）已整体加入 `.gitignore`，**不要提交到公开仓库**。仓库里的 `monitor_core.py`、`template.html` 已移除真实密钥与单号，仅保留占位符与示例配置。

## 常见问题

- **顺丰返回「查询无结果」**：多为手机尾号与该单收/寄件人不匹配、快件尚未揽收，或快递100 尚未同步该单轨迹；可换尾号重试、稍后再试，或点「Key查询」确认不是免费通道问题。
- **免 Key 额度耗尽**：页面会提示并保留旧轨迹，次日自动重试；在「自动更新设置」里填好 API Key 所属账户的总配额可让估算更准确。
- **Key 消耗意外偏高**：检查是否频繁点了「Key查询」、免费额度当日是否已用完，以及「自动更新间隔」是否过短。
- **页面样式缺失**：执行 `npm install` 后重新刷新 / 重新生成页面（`python update.py` 或网页里任意保存操作都会重写 `express-monitor.html`）。

## License

MIT
