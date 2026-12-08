# 用 Redis 开发一个聊天室网站

- 班级：24HCIP卓越大数据工程师本科1班
- 学号：2024103051144
- 姓名：罗敏轩
- GitHub：<https://github.com/Agares-luo/24HCIP-1--2024103051144----Redis->
- 技术栈：Python 3 + Flask + MySQL 8.0 + Redis + PyMySQL + redis-py

面向 50 人以内内部聊天室：昵称登录、30 分钟会话、最近消息、在线成员、120 秒重复内容限流、历史分页、热冷分层与故障恢复。

## 一、架构类型

**分层单体（Layered Monolith）+ 旁路缓存（Cache-Aside）+ 热冷分层存储（Hot-Cold Tiering）**

| 层 / 组件 | 职责 | 禁止事项 |
| --- | --- | --- |
| 视图层（Jinja 模板） | 页面渲染、Cookie 下发与读取、表单校验提示 | 不直接连接 Redis / MySQL |
| 实时服务层 `src/services/realtime.py` | 昵称占位、令牌、热消息、在线集合、限流 | 不落库、不做历史分页 |
| 持久服务层 `src/services/persist.py` | 账号、消息归档、审计、历史分页 | 不参与毫秒级限流 |
| 归档机制 `src/services/archiver.py` | 批量、幂等写入 MySQL | 不修改热窗口内容 |
| Redis 热区 | 当前会话、最近 200 条、在线状态、限流标记 | 不作唯一数据源 |
| MySQL 冷区 | 历史消息、账号、审计日志 | 不承担实时判定 |

更完整的架构图、六条数据流向、表与 key 清单见 [docs/architecture.md](docs/architecture.md)。

## 二、数据架构

MySQL 三张表（[sql/schema.sql](sql/schema.sql)）：

- `account`：昵称唯一约束 `uk_account_nickname`，昵称唯一性的最终裁决。
- `message`：幂等键 `uk_message_msg_key`、时间索引 `idx_message_sent_at`、昵称+序号复合索引 `idx_message_nickname_seq`。
- `audit_log`：登录 / 登出审计，昵称+时间复合索引。

Redis 六类 key：

| key | 类型 | 用途 | 过期策略 | 可重建 |
| --- | --- | --- | --- | --- |
| `chat:nicknames` | Set | 昵称原子去重 | 不过期 | 从账号表重建 |
| `chat:token:<token>` | String | 会话令牌 | 1800 秒滑动过期 | 不能，需重新登录 |
| `chat:hot` | List | 最近 200 条消息 | LTRIM 控长 | 从消息表最近 200 条重建 |
| `chat:pending` | List | 待归档消息 | 归档后移除 | 不需要 |
| `chat:online` | Set | 在线成员 | 10 分钟无活动清理 | 不能，属易失状态 |
| `chat:last_active` | Hash | 成员最近活跃时间戳 | 与在线集合同时清理 | 不能，属易失状态 |
| `chat:ratelimit:<昵称>:<内容摘要>` | String | 120 秒重复内容限流 | 120 秒 | 不需要 |
| `chat:seq:<昵称>` | String | 昵称内消息序号 | 不过期 | 从消息表 MAX(seq) 重建 |

## 三、运行步骤

### 1. 准备 MySQL 与 Redis

```powershell
mysql -u root -p < sql/schema.sql
```

创建应用账号（示例，密码需与 `.env` 一致）：

```sql
CREATE USER 'chat_app'@'localhost' IDENTIFIED BY '你的密码';
GRANT ALL PRIVILEGES ON chatroom.* TO 'chat_app'@'localhost';
FLUSH PRIVILEGES;
```

启动 Redis 5.0.14.1（本机 Windows 便携版，监听 `127.0.0.1:6380`，`.env` 中 `REDIS_PORT=6380`）。

### 2. 配置环境变量

```powershell
Copy-Item .env.example .env
# 编辑 .env：MYSQL_PASSWORD、SECRET_KEY 等
```

### 3. 安装依赖并启动

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

访问 <http://127.0.0.1:5000>，输入昵称即可进入。打开普通窗口与无痕窗口分别登录「张三」「李四」可验证在线成员。

## 四、Trae 使用说明

- 在 Trae 中打开本仓库根目录，使用内置终端创建虚拟环境、安装依赖、执行 `python run.py` 与测试脚本。
- 源码、SQL、文档均在 Trae 编辑器中编写；报错与修复过程通过 Trae 对话排查。
- 版本管理使用 Trae 源代码管理面板暂存、提交、推送，提交信息采用 `feat:` / `fix:` / `docs:` / `test:` / `chore:` 前缀。

## 五、验收对照表

| 编号 | 验收项 | 实现 | 实测结果 |
| --- | --- | --- | --- |
| F1 | 昵称登录、并发唯一 | `SADD` + `SET NX` 登录 Lua；账号表唯一索引 | 10 轮 × 10 线程：每轮 `{302: 1, 409: 9}`、账号表 1 行，10/10 轮 PASS |
| F2 | 30 分钟会话 | 令牌 TTL 1800 秒，滑动续期 | TTL=1800；删除令牌后 `/chat` 返回 302 跳转 `/login` |
| F3 | 首屏最近 20 条 | `LRANGE chat:hot 0 19` | 首屏 20 条，含昵称、内容、时间 |
| F4 | 500 字限制、120 秒重复限流 | `SET NX EX 120`，返回剩余秒数 | 10 轮 × 10 线程：每轮 `{200: 1, 429: 9}`、剩余 120 秒，不同内容 200，10/10 轮 PASS |
| F5 | 在线人数与成员 | `chat:online` Set + `chat:last_active` Hash，Lua 清理 10 分钟无活动成员 | 双窗口显示 2 人；超时成员从 Set 与 Hash 同时清除；登出双删 |
| F6 | 历史每页 20 条、游标翻页 | `WHERE id < ? ORDER BY id DESC LIMIT 20` | 前三页 20 条/页，id 不重叠；最早页提示出现 |
| F7 | 热窗口 ≤ 200，历史可查 | Lua `LPUSH` + `LTRIM 0 199` | `LLEN chat:hot = 200`，MySQL 300 条可翻查 |
| N1 | 并发正确性 | 登录 Lua 与 `SET NX EX` 限流 | 登录 10 轮：10×302 + 90×409；限流 10 轮：10×200 + 90×429，PASS |
| N2 | 发送 P95 ≤ 100 ms | Redis 原子写入，不阻塞 MySQL | 100 条 P95 26.0 ms（Redis 5.0.14.1） |
| N3 | 3 秒内落库 | 后台归档线程 1 秒轮询、批量写入 | 300 条平均 61.76 ms，最大 400 ms，超过 3 秒 0 条 |
| N4 | 清空 Redis 可重建 | `scripts/rebuild_redis.py` + `reconcile.py` | Redis 5 上重建后昵称 26、热窗口 200、序号 15，对账差异全 0、pending 0 |

## 六、测试脚本

| 脚本 | 用途 |
| --- | --- |
| `scripts/test_login_concurrent.py` | F1 / N1 并发登录唯一性 |
| `scripts/test_rate_limit.py` | F4 重复内容限流 |
| `scripts/seed_messages.py --count 300` | 造历史数据，便于 F3/F6/F7 验收 |
| `scripts/bench_send.py --count 100` / `1000` | N2 发送接口 P95 |
| `scripts/latency_report.py` | N3 归档时延统计 |
| `scripts/rebuild_redis.py` | N4 从 MySQL 重建 Redis |
| `scripts/reconcile.py` | 两库对账，差异为 0 才通过 |

## 七、本机环境说明（如实记录）

- MySQL：8.0.43。项目库 `chatroom` 已导入系统服务 `MySQL80`（**127.0.0.1:3306**），应用账号 `chat_app` 仅授权 `chatroom.*`；原用户态 3307 实例保留作回退，改 `.env` 的 `MYSQL_PORT` 即可切换。`sql/schema.sql` 本身与端口无关。
- Redis：指导书建议 5.0+。已完成升级验收：使用 tporadowski/redis **5.0.14.1** Windows 便携版，独立运行在 **6380** 端口（`C:\Users\a8763\.cache\redis-5.0.14.1`），`.env` 指向 6380；原 3.0.504（6379）保持原状未改动，可随时回退。
- Git：本机原未安装，使用便携版 MinGit 完成本地提交；已通过 GitHub 个人访问令牌（PAT）推送，令牌未写入仓库。
- 过程证据：Trae 编辑、终端、源代码管理与 AI 对话截图见交付物 `Trae过程证据.docx`；`.env`、密码、PAT 均未入库。
