# 架构与数据架构说明

## 1. 总体架构

```mermaid
flowchart LR
    U[浏览器] --> V[视图层 Flask + Jinja]
    V --> R[实时服务层]
    V --> P[持久服务层]
    R --> RD[(Redis 热区)]
    RD -->|chat:pending| A[归档线程]
    A --> M[(MySQL 冷区)]
    P --> M
    P -->|历史为空时回源| R
```

- 视图层只做渲染、Cookie 与表单提示，不直接调用 Redis / MySQL。
- 实时服务层负责昵称占位、令牌、热消息、在线状态、限流，不访问 MySQL。
- 持久服务层负责账号、归档、审计、历史分页，不参与毫秒级限流。
- Redis 是可从 MySQL 重建的加速层；MySQL 是账号与历史的权威持久层。

## 2. 六条数据流向

### 路径 1：登录

1. 校验昵称长度 1–32、无控制字符。
2. Redis Lua 原子执行：`SADD chat:nicknames` 占位昵称，`SET chat:nicktoken:<昵称> <token> NX EX 1800` 占位当前会话。
3. 占位成功才写 MySQL `account`（`INSERT IGNORE` + 昵称唯一索引），写审计 `login`。
4. 写 `chat:token:<token> = 昵称`，TTL 1800 秒；Cookie 只保存随机令牌，HttpOnly + SameSite=Lax。
5. 失败分支：昵称已有活跃会话返回 409；Redis 不可用返回 503；MySQL 不可用回滚占位并返回 503。

### 路径 2：发送消息

1. 校验非空、单条 ≤ 500 字。
2. `SET chat:ratelimit:<昵称>:<内容摘要> 1 NX EX 120`：成功才放行；失败读取 TTL，返回 429 与“请等待 N 秒”。
3. Redis Lua 原子完成：`INCR chat:seq:<昵称>` → 组装消息体 → `LPUSH chat:hot` → `LTRIM chat:hot 0 199` → `LPUSH chat:pending`。
4. 写入成功即返回 200，不等待 MySQL；`chat:pending` 由后台归档线程批量落库。
5. 失败分支：Redis 不可用时返回 503；MySQL 不可用不影响发送。

消息体：

```json
{"key":"张三:12","nickname":"张三","content":"你好","seq":12,"sent_at":1796626000000}
```

### 路径 3：读热消息

1. `LRANGE chat:hot 0 19` 取首屏 20 条。
2. 热窗口为空时回源 MySQL 最近 200 条，在锁 `chat:hot:lock` 保护下只回填 200 条，禁止灌全量历史。
3. 页面每 3 秒轮询 `/api/messages`，同时刷新在线成员。

### 路径 4：读历史消息

1. 只走 MySQL，不读 Redis。
2. 主键游标分页：`WHERE id < before_id ORDER BY id DESC LIMIT 21`，多取 1 条判断是否还有更早数据。
3. 每页展示 20 条并带 `#id`，到最早一页显示“已经是最早一页”。
4. MySQL 不可用返回 503 页面。

### 路径 5：在线用户与登出

1. 登录、发送、页面轮询、1 分钟心跳都会同时 `SADD chat:online <昵称>` 与 `HSET chat:last_active <昵称> <时间戳>`，并把两个 key 的 TTL 续到 1200 秒（2 × 10 分钟）。
2. 读取在线列表前用 Lua 原子清理：Hash 中缺时间、时间非法或早于 `now-600` 的成员从 Set 与 Hash 同时删除；只在 Set 或只在 Hash 中残留的孤儿数据一并清除，避免两边不一致。
3. 登出：删除 `chat:token:<token>` 与 `chat:nicktoken:<昵称>`（仅当令牌匹配），`SREM chat:online` + `HDEL chat:last_active`，写审计 `logout`，删除 Cookie。

### 路径 6：故障分支

- **MySQL 停机**：发送与聊天仍由 Redis 完成，页面显示黄色降级横幅；历史页返回 503；`chat:pending` 保留不丢；恢复后归档线程自动追平。
- **Redis 被清空**：运行 `scripts/rebuild_redis.py` 从账号表恢复昵称集合、从消息表恢复最近 200 条与各昵称最大序号；再运行 `scripts/reconcile.py`，差异应为 0。
- **归档中断**：待归档队列保留，重启后继续消费；消息唯一键 `msg_key` 保证重复归档被 `INSERT IGNORE` 丢弃。

## 3. MySQL 表与约束

| 表 | 关键字段 | 约束 |
| --- | --- | --- |
| `account` | 昵称、创建时间、最近登录时间、状态 | `uk_account_nickname(nickname)` 唯一 |
| `message` | 幂等键、昵称、内容、序号、发送时间、归档时间 | `uk_message_msg_key` 唯一；`idx_message_sent_at`；`idx_message_nickname_seq(nickname, seq)` |
| `audit_log` | 昵称、动作、IP、时间 | `idx_audit_nickname_time(nickname, created_at)` |

归档顺序：`chat:pending` 尾部是最老消息，归档线程每次取最多 100 条，按发送时间正序 `INSERT IGNORE`，保证自增 `id` 与发送顺序一致，历史游标分页不重不漏。

## 4. Redis key 清单

| key | 类型 | 过期 / 控长 | 能否重建 |
| --- | --- | --- | --- |
| `chat:nicknames` | Set | 不过期 | 能，从 `account` 全量重建 |
| `chat:token:<token>` | String | 1800 秒滑动 | 不能，需重新登录 |
| `chat:nicktoken:<昵称>` | String | 1800 秒滑动 | 不能 |
| `chat:hot` | List | `LTRIM 0 199` | 能，从 `message` 最近 200 条重建 |
| `chat:pending` | List | 归档后移除 | 不需要 |
| `chat:online` | Set | 10 分钟无活动由 Lua 清理，TTL 1200 秒 | 不能，易失状态 |
| `chat:last_active` | Hash | 与在线集合同步清理，TTL 1200 秒 | 不能，易失状态 |
| `chat:ratelimit:<昵称>:<摘要>` | String | 120 秒 | 不需要 |
| `chat:seq:<昵称>` | String | 不过期 | 能，从 `MAX(seq)` 重建 |

## 5. 一致性与恢复策略

- 写路径为 Write-Behind：请求只写 Redis，归档线程异步落 MySQL；允许的丢失窗口是“消息已入 `chat:pending` 但尚未提交 MySQL”的极短时间，进程被杀时最多丢失 pending 中未提交的批次。
- 读路径为 Cache-Aside：热窗口为空才回源 MySQL，且只回填最近 200 条。
- 幂等：Redis 消息体中的 `key` 与 MySQL `message.msg_key` 共用同一值，`uk_message_msg_key` 保证重复归档不重复入库。
- 关联：两库以昵称逻辑关联，不建外键、不做跨库 JOIN；消息表冗余昵称，历史查询无需关联账号表。
- 对账：`scripts/reconcile.py` 比较昵称集合、最近 200 条消息键、各昵称最大序号及 pending；全部为 0 才输出“对账通过”。

## 6. 为什么不能只用 Redis

1. **唯一性约束**：Redis 的 `SADD` 只是单命令原子占位，缺少数据库级持久唯一约束；进程崩溃、主从切换或误清空都可能破坏唯一性，最终仍需要 MySQL 唯一索引裁决。
2. **历史翻查**：聊天室要求更早消息长期可查，全部放 Redis 会持续占用内存；MySQL 可按主键游标稳定分页，成本低且可靠。
3. **内存成本与持久性**：Redis 内存价格远高于磁盘，且本方案明确它是可重建加速层；账号、消息、审计必须落盘。

## 7. 关键实现位置

| 能力 | 文件 |
| --- | --- |
| 登录 / 会话 / 限流 / 热消息 / 在线 | `src/services/realtime.py` |
| 归档线程 | `src/services/archiver.py` |
| 账号 / 消息 / 审计 / 历史分页 | `src/services/persist.py` |
| 路由 | `src/views/auth.py`、`src/views/chat.py`、`src/views/history.py` |
| 建表脚本 | `sql/schema.sql` |
| 重建 / 对账 / 压测 / 并发测试 | `scripts/` |
