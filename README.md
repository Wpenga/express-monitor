# express-monitor · 多单号快递轨迹监控

本地运行的多单号快递轨迹监控工具：后台 Python 定时抓取轨迹 → 生成单文件监控网页（时间线 + 地图 + 耗时统计）→ 按订单配置把更新推送到企业微信 Webhook，通知文案支持自定义模板。

## 功能特性

- **多单号监控**：网页里新增 / 编辑 / 删除 / 排序查看，每个单号可单独备注、绑定通知群、开关监控。
- **轨迹抓取**：调用快递100 实时查询接口，**免 Key 免费额度优先，失败才回退到自己的 API Key**，尽量不消耗配额；支持「Key 查询」按钮手动强制走 Key。
- **时间线看板**：左侧时间栏（时间 + 周几 + 日期）、中间时间轴、右侧进度描述，最新节点高亮；卡片直接显示寄出日期、已寄出天数、签收后全程总耗时。
- **地图示意**：按节点文本中的城市做标注与连线（腾讯地图 GL，GCJ-02；需联网）。
- **自动更新**：按周期间隔（如每 3/6 小时）或每天固定时刻抓取；配额耗尽自动退避到次日 00:10；网页不需要一直开着。
- **企业微信通知**：支持多个 Webhook 地址、按单号指定推送群；触发条件多选（轨迹变化 / 进入派送 / 已签收，阶段类每单只触发一次，多条件合并且只发一条）。
- **通知模板**：内联企业微信 Markdown 模板 + 变量替换，网页里可预览、恢复默认、按当前模板测试发送。
- **配额估算**：按「账户总配额 − 本地累计 Key 成功调用数」估算剩余次数并展示在页面。

## 目录结构

```
express-monitor/
├── monitor_core.py        # 核心：配置/抓取/解析/通知/模板渲染/网页生成
├── server.py              # 本地 HTTP API + 定时调度线程（127.0.0.1:8767）
├── update.py              # 命令行一次性刷新全部启用单号（可配系统计划任务）
├── template.html          # 网页模板（Astryx 主题变量 + JS，运行时注入状态 JSON）
├── config.example.json    # 配置示例（复制为 config.json 后修改）
├── package.json           # 仅用于 Astryx 主题 CSS / 设计规范（npm install）
├── .gitignore             # 忽略运行数据与备份文件
└── （运行时生成，不入库）
    ├── config.json        # 你的真实配置：单号、手机尾号、Webhook Key
    ├── traces.json        # 各单号最新轨迹与历史快照
    ├── usage.json         # 每日调用统计（免 Key 次数 / Key 消耗）
    └── express-monitor.html  # 生成的单文件监控页（内嵌状态数据）
```

## 环境要求

- **Python 3.10+**（仅标准库，无需 pip 安装）
- **Node.js 18+**（可选，仅用于安装 Astryx 主题包，让页面样式完整；不装也能打开页面）
- 可访问外网：快递100 API、企业微信 Webhook、腾讯地图 JS（地图部分）
- 快递100 的 API 查询需要参考 [kuaidi100-skill](https://skillhub.cn/skills/clawhub_kuaidi100-api/kuaidi100-skill) 的配置方式准备 `config.json` 里的 `apiKey`（见下方「快递100 接入」）

## 快速开始

```bash
# 1. 安装前端主题（可选但推荐，生成页面时会内联 node_modules 里的主题 CSS）
npm install

# 2. 准备配置
cp config.example.json config.json

# 3. 修改 monitor_core.py 里的 SKILL_DIR 指向你的 kuaidi100-skill 目录（见下节）

# 4. 启动本地服务（API + 自动更新调度，默认 http://127.0.0.1:8767）
python server.py

# 5. 浏览器打开生成的页面（或直接打开工作目录里的 express-monitor.html）
```

启动后也可以在页面里直接操作：新增单号保存后立即抓取一次；设置 Webhook、通知条件、通知模板、自动更新频率。

一次性刷新（不启动常驻服务）：

```bash
python update.py
```

## 快递100 接入

轨迹查询走快递100 的实时查询接口：

```
GET https://api.kuaidi100.com/stdio/queryTrace?key=<免Key填 null | 你的apiKey>&kuaidiNum=<单号>&phone=<顺丰收/寄件人手机号后4位>
```

- `monitor_core.py` 里 `SKILL_DIR` 默认指向本机 skill 目录（`...\skills\kuaidi100-skill`），每次查询前从其中的 `config.json` 读取 `apiKey`。**请改成你自己的路径**。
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
| `notify_conditions` | 触发条件（多选，满足任一即推送）：`on_change` 轨迹变化、`on_delivering` 进入派送、`on_signed` 已签收 |
| `notify_template` | 企业微信 Markdown 通知模板，支持 `{{变量}}`；留空或删除则使用内置默认模板 |
| `schedule` | 自动更新：`enabled` 开关、`mode` 为 `interval`（按周期）或 `daily`（每天定时）、`daily_time`（`HH:MM`）、`interval_hours`、`interval_minutes`；小时和分钟不能同时为 0 |
| `quota` | 配额估算：`total` 账户总配额、`warn_below` 低配额提醒阈值、`stop_when_empty` 估算用尽后是否暂停用 Key（仍会先尝试免 Key） |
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
**寄出**：{{ship_date}}（{{ship_weekday}}）{{ship_time}} · 从 {{ship_city}}
**路线**：{{origin}} → {{destination}}
**状态**：<font color="info">{{status}}</font>
**最新节点**：{{latest_time}} {{latest_context}}
**已寄出**：{{elapsed}}（第 {{elapsed_day_no}} 天）
**{{duration_label}}**：{{duration}}{{delivered_line}}
**触发条件**：{{triggers}}
```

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
- **通知去重**：轨迹内容签名变化才判定「轨迹变化」；派送 / 签收阶段每单各只通知一次，多个条件命中合并为一条。
- **地图说明**：网页模板里腾讯地图的 `serviceHost` 使用了 `__WB_HTTP_PORT__` / `__WB_TMAP_SECRET__` 占位符（WorkBuddy 预览环境会自动替换为合规代理）。**独立部署到普通浏览器时地图可能不显示**，需要替换为你自己的腾讯地图 JS API 配置；其余功能（时间线、统计、通知）不受影响。
- **开机自启**：可自行用 Windows 计划任务 / 启动项脚本运行 `python server.py`；页面无需保持打开。
- **隐私与安全**：`config.json`（含 Webhook Key、单号、手机尾号）、`traces.json`、`usage.json`、`express-monitor.html` 均已加入 `.gitignore`，**不要提交到公开仓库**。仓库里的 `monitor_core.py`、`template.html` 已移除真实密钥与单号，仅保留占位符与示例配置。

## 常见问题

- **顺丰返回「查询无结果」**：多为手机尾号与该单收/寄件人不匹配、快件尚未揽收，或快递100 尚未同步该单轨迹；可换尾号重试、稍后再试，或点「Key查询」确认不是免费通道问题。
- **免 Key 额度耗尽**：页面会提示并保留旧轨迹，次日自动重试；在「自动更新设置」里填好 API Key 所属账户的总配额可让估算更准确。
- **Key 消耗意外偏高**：检查是否频繁点了「Key查询」、免费额度当日是否已用完，以及「自动更新间隔」是否过短。
- **页面样式缺失**：执行 `npm install` 后重新刷新 / 重新生成页面（`python update.py` 或网页里任意保存操作都会重写 `express-monitor.html`）。

## License

MIT
