# membox 产品功能定义（PRD v0.1）

> 目标读者：在 `omarchy-dev` 上用 **OpenCode + Blood v0.0.27** 实现 membox 的编码 Agent，以及评审它的 Scott。
> 本文所有命令、JSON、SQL、标识符和代码片段均为英文，不含中文字符。
> 状态：v0.1 规格，已按 Blood v0.0.27 发行包自带的 `pkg.sig` 与包文档核实能力边界（见第 9 节）。

---

## 0. Why This Design（Steve Jobs 式产品评审）

**一句话定位：One brain for all your coding agents — zero setup, zero bloat, zero stale junk.**
（所有编码 Agent 共用的一个大脑：零配置、零臃肿、零过期垃圾。）

初版设想是 12 个 CLI 命令、6 个 MCP 工具、一张带 `kind` / `entities` / `confidence` 的 9+ 字段表，外加一个人工处理的冲突收件箱。用 Jobs 的标准审视，这些都是"让用户替系统做决定"的负担：

| 砍掉的东西 | 为什么砍 | 用什么替代 |
| --- | --- | --- |
| `membox init` | 用户不该先"安装记忆"才能用记忆 | 首次运行自动建库、自动识别仓库 |
| `kind` 枚举（decision / pitfall / convention / fact / preference） | Agent 每次都要分类，分类本身经常错，检索也不依赖它 | 一句清楚的 `note`，加可选 `tags` |
| `entities`、`confidence` | 需要额外抽取与打分逻辑，v0.1 没有消费者 | 不做 |
| 手工 `conflicts` 收件箱与 `conflicts` 命令 | 把冲突管理推给用户或 Agent，记忆库会越积越乱 | 同一 `(scope, topic)` 再次写入时**自动演进（supersede）**旧记忆，版本链保留可审计 |
| `supersede` 独立命令/工具 | 与"记住"是同一件事 | 合并进 `remember` |
| `export` / `import` / `stats` / `gc` | 早期没有真实需求；数据库本身就是标准 SQLite 文件，可用 `sqlite3` 直接查看 | 过期采用"读取时判定"，无需后台清理任务 |
| `memory_list_conflicts`、`memory_context_pack`、`memory_supersede` | 工具越多，Agent 越容易选错 | 4 个工具：`brief` / `remember` / `recall` / `forget` |
| 向量 embedding、LLM 自动抽取、云同步 | 引入依赖、网络、成本和不确定性 | 本地 FTS5 + BM25，确定性、可测试 |

**保留下来的只有四件事：开场拿简报（brief）、记住（remember）、回想（recall）、忘记（forget）。**
前端极度简单；后端用 `bsqlite` + `mcp.*` + `verify.Model` 保证严谨：同一主题永远只有一条生效记忆，版本链永不成环，失效记忆永不出现在结果里，多 Agent 并发写入不丢数据。

---

## 1. 产品定位与核心价值

### 1.1 痛点
Scott 同时使用 OpenCode、Pi、Claude Code、Codex、Cursor 等多个编码 Agent。在一个 Agent 里踩过的坑、定下的项目约定（例如"部署分支是 `release`"、"这个仓库的测试必须先起本地 Postgres"），换一个 Agent 就失忆，只能重新解释；各家自带的记忆文件（如 `AGENTS.md`、`CLAUDE.md`）格式不一、互不相通，而且旧结论被新结论推翻后往往还留在文件里，继续误导 Agent。

### 1.2 目标用户
- 同时使用两个以上编码 Agent 的个人开发者与技术负责人（首要用户：Scott 本人）。
- 在同一台机器上并行跑多个 Agent / worktree 的重度用户。
- 后续开源后：希望给 Agent 加一层轻量、本地、可审计共享记忆的开发者。

### 1.3 差异化

| 方案 | 问题 | membox |
| --- | --- | --- |
| 各 Agent 自带 memory / 规则文件 | 各自为政，格式不同，旧结论不失效 | 一个本地库，所有 Agent 通过同一 MCP 或 CLI 读写 |
| 向量库 / Docker 化 MCP 记忆服务 | 要装运行时、要 embedding 模型、启动慢、难审计 | 单个原生二进制，无运行时依赖，毫秒级冷启动 |
| 纯 Markdown 手工维护 | 靠人记得更新，容易堆积过期内容 | 同主题自动演进，TTL 自动失效，软删可审计 |

### 1.4 为什么选 Blood
- **单文件、零依赖**：Blood 编译为原生二进制；`bsqlite` 是纯 Blood 实现的 SQLite 3，`mcp` 是纯 Blood 的 MCP 协议栈，不需要 C 库或 FFI。
- **原生 `bsqlite`**：支持 SQLite 文件格式、WAL、FTS5 与 `bm25` 排序。
- **原生 `mcp.*`**：v0.0.27 提供 stdio MCP 服务端，兼容新旧协议版本。
- **`verify.Model`**：可以对记忆状态机做穷举模型检查，把"同一主题只有一条生效记忆"这类规则变成可证明的不变量。
- **属性测试**：`std.Tape` 驱动的随机测试与自动 shrink，适合压并发与边界输入。

---

## 2. 设计原则与 v0.1 明确不做（Non-Goals）

### 2.1 设计原则
1. **零配置**：不需要 `init`，不需要配置文件。
2. **四个动作**：用户和 Agent 只需要记住 brief、remember、recall、forget。
3. **系统负责去旧**：同主题新记忆自动取代旧记忆；到期自动失效；删除是软删。
4. **永不撑爆上下文**：所有返回都有条数与字节硬上限，截断必须显式标记。
5. **确定性**：不调用 LLM，不做 embedding，同样输入得到同样结果。
6. **可审计**：任何演进、失效、删除都不物理删除数据，`history` 可追溯。
7. **stdout 干净**：`membox mcp` 的 stdout 只输出 MCP 协议帧，日志一律写 stderr。

### 2.2 v0.1 不做
- 不做 `init` 命令。
- 不做人工冲突收件箱、`conflicts` 命令或 `memory_list_conflicts` 工具。
- 不做独立的 `supersede` 命令或工具。
- 不做 `export` / `import` / `stats` / `gc`。
- 不做 `kind`、`entities`、`confidence` 字段。
- 不做向量 embedding、语义检索、LLM 自动抽取记忆。
- 不做云同步、多机同步、HTTP MCP（只用 stdio）。
- 不做物理删除、恢复（unforget）与硬清理。
- 不碰 TLS、加密、JWT；不使用 C FFI（`bsqlite.cabi` 属于 workspace-only 且带 `ffi` 能力）；不使用 `mcp.http` / `mcp.oauth`。
- 不做 Windows 专项适配（锁语义不同，见第 9 节）；v0.1 目标平台为 Linux（`omarchy-dev`）与 macOS。

---

## 3. 零配置与作用域

### 3.1 数据库位置
- 默认：`~/.local/share/membox/membox.db`（Linux 与 macOS 一致，便于两端行为相同）。
- 若设置了环境变量 `MEMBOX_DB`，使用该路径（测试与多库场景）。
- 首次任意命令运行时，若目录或数据库不存在则自动创建目录、建库、建表并写入 `schema_version`。并发首次启动必须安全（见 5.4）。

### 3.2 作用域（scope）
- `global`：所有项目共享。
- `repo:<id>`：当前项目。
- 自动识别规则：
  1. 从当前工作目录向上查找包含 `.git` 的最近目录（`.git` 可以是目录，也可以是 worktree 的 `.git` 文件）。
  2. 若是 worktree（`.git` 为文件），解析 `gitdir:` 指向，再通过 `commondir` 找到主仓库，使同一仓库的多个 worktree 共享同一 `repo:<id>`。
  3. `id` = 主仓库根目录真实路径（解析符号链接后）的稳定哈希，取前 16 个十六进制字符。实现可使用 Blood 标准库已有的非加密哈希；写代码前用 `blood map --sig` 确认可用函数。
  4. 找不到 `.git` 时，以当前工作目录真实路径按同样方式生成 `repo:<id>`（cwd fallback）。
- 不调用外部 `git` 进程，只读文件。
- CLI 用 `--global` 写入 `global`；MCP 用 `scope` 参数选择。
- `brief` 与默认 `recall` 同时覆盖"当前 repo + global"。

### 3.3 来源 Agent
- 环境变量 `MEMBOX_AGENT`（例如 `opencode`、`claude-code`、`codex`、`pi`、`cursor`）写入 `source_agent`；未设置时记为 `unknown`。

---

## 4. 最小数据模型（bsqlite）

### 4.1 字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | TEXT PRIMARY KEY | 形如 `mb_` + 16 位小写十六进制，随机生成 |
| `scope` | TEXT NOT NULL | `global` 或 `repo:<id>` |
| `topic` | TEXT NULL | 可选的短主题锚点，如 `deploy-branch`；规范化为小写、去首尾空白 |
| `note` | TEXT NOT NULL | 一句清楚的记忆，UTF-8，1–2000 字节 |
| `tags` | TEXT NOT NULL | JSON 字符串数组，默认 `[]`，最多 10 个 |
| `status` | TEXT NOT NULL | `active` / `superseded` / `expired` / `forgotten` |
| `supersedes_id` | TEXT NULL | 本条取代的上一条记忆 id |
| `source_agent` | TEXT NOT NULL | 写入来源 |
| `created_at` | INTEGER NOT NULL | Unix 毫秒 |
| `expires_at` | INTEGER NULL | Unix 毫秒；到期即视为 `expired` |

### 4.2 建议 Schema

```sql
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
  id TEXT PRIMARY KEY,
  scope TEXT NOT NULL,
  topic TEXT,
  note TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL CHECK (status IN ('active','superseded','expired','forgotten')),
  supersedes_id TEXT REFERENCES memories(id),
  source_agent TEXT NOT NULL DEFAULT 'unknown',
  created_at INTEGER NOT NULL,
  expires_at INTEGER
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_active_topic
  ON memories(scope, topic)
  WHERE topic IS NOT NULL AND status = 'active';

CREATE INDEX IF NOT EXISTS ix_scope_status ON memories(scope, status, created_at);
CREATE INDEX IF NOT EXISTS ix_supersedes ON memories(supersedes_id);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
  topic, note, tags, cjk,
  tokenize = 'unicode61'
);
```

说明：
- `ux_active_topic` 是部分唯一索引，是"同一 `(scope, topic)` 最多一条 active"的数据库级兜底。**实现第一步必须验证 bsqlite v0.0.27 支持部分索引（`CREATE INDEX ... WHERE`）**；若不支持，则在 `BEGIN IMMEDIATE` 写事务内先查后写来保证唯一性，并在 README 记录这一差异。
- `memories_fts` 使用独立内容表，由应用在同一事务内维护（插入新行、状态变化时删除对应 FTS 行），不依赖触发器。`memories_fts.rowid` 对应 `memories.rowid`。只有 `active` 记忆进入 FTS。
- `cjk` 列存放中文等无空格文字的二元切分结果（见 4.3）。

### 4.3 检索方案（基于实测能力）
已核实：Blood v0.0.27 的 `bsqlite` **支持 FTS5 虚拟表与 `bm25()` 排序**，支持 `unicode61` 与 `porter` 分词器，**不支持 `trigram` 分词器**（测试中明确断言返回 `Unsupported`）。`unicode61` 会把连续汉字当作一个整体 token，因此一段连续中文会被当成一个整体 token，查询其中的子串无法命中。

因此采用确定性的应用层二元切分：
1. 写入时，对 `topic`、`note`、`tags` 中每一段连续的 CJK 字符（Unicode Han、Hiragana、Katakana、Hangul）生成相邻二元组，以空格连接写入 `cjk` 列。例如一个四字中文词会被切成 3 个相邻二元组；单字段落为单字。
2. 查询时，对查询串做同样处理；拉丁词按空白切分。
3. 每个词项都用双引号包成 FTS5 短语并转义内部双引号，避免用户输入被当作 FTS5 运算符；拉丁词最后一个词项追加 `*` 做前缀匹配；所有词项以 `OR` 连接。
4. 排序：`bm25(memories_fts)` 升序（值越小越相关），同分按 `created_at` 降序，再按 `id` 升序，保证结果稳定。
5. 过滤：只取 `status = 'active'` 且未到期的行，作用域为当前 repo 与 `global`（或显式指定）。
6. 空查询：`recall` 返回错误；浏览全部请用不带参数的 `membox`。

```sql
SELECT m.id, m.scope, m.topic, m.note, m.tags, m.created_at,
       bm25(memories_fts) AS rank
FROM memories_fts
JOIN memories m ON m.rowid = memories_fts.rowid
WHERE memories_fts MATCH ?
  AND m.status = 'active'
  AND (m.expires_at IS NULL OR m.expires_at > ?)
  AND m.scope IN (?, 'global')
ORDER BY rank ASC, m.created_at DESC, m.id ASC
LIMIT ?;
```

### 4.4 多 Agent 并发读写
- 建库时执行 `PRAGMA journal_mode=WAL;`。bsqlite 文档说明：POSIX 上 WAL 写者之间共享数据库，只在单个写事务期间持有 WAL 写锁；读者可与写者并行。
- 每个连接打开后调用 `Database.set_busy_timeout`，默认 5000 ms。
- 所有写操作使用 `Database.transaction_immediate`，在事务内完成：到期落账、查同主题 active、旧行置 `superseded`、插入新行、维护 FTS。
- 遇到 `Error.Busy` 时指数退避重试，最多 5 次；仍失败则返回明确错误，绝不部分写入。
- 时间戳由应用通过 `std.sys.Clock` 取得后作为参数写入；不要依赖 SQL 的 `'now'`，因为 bsqlite 的 SQL 时钟在设置前停在固定时间。
- 数据库目录权限 0700，文件 0600（尽力而为）。

---

## 5. 记忆状态机与冲突处理

### 5.1 状态
- `active`：生效，可出现在 `brief` 与 `recall`。
- `superseded`：被同一 `(scope, topic)` 的新记忆取代。
- `expired`：超过 `expires_at`。
- `forgotten`：被 `forget` 软删除。

### 5.2 规则
1. **remember（带 topic）**：在一个写事务中：
   - 先把该 scope 下已到期但仍标记为 `active` 的行落账为 `expired` 并移出 FTS。
   - 若存在同 `(scope, topic)` 的 `active` 行：
     - 若 `note` 与 `tags` 完全相同：视为幂等重试，不写入，返回原 `id`，`unchanged: true`。
     - 否则：旧行置 `superseded` 并移出 FTS；插入新 `active` 行，`supersedes_id` 指向旧行。
   - 若不存在：插入新 `active` 行。若该 topic 最近一条是 `expired` 或 `forgotten`，新行的 `supersedes_id` 指向它，保持版本链连续。
2. **remember（不带 topic）**：总是插入新行；若同 scope 已有 `note` 完全相同的 `active` 行，视为幂等重试，返回原 `id`。
3. **forget(id)**：`active` 或 `superseded` 或 `expired` 行置为 `forgotten` 并移出 FTS；对已是 `forgotten` 的行重复调用返回成功且 `unchanged: true`；id 不存在返回 not found。
4. **到期**：读取时以 `expires_at <= now` 判定为已过期，即使尚未落账也绝不返回；下一次写事务顺带落账为 `expired`。因此不需要后台 `gc`。
5. **superseded / expired / forgotten 都是终态**，不会回到 `active`。要"恢复"一个旧结论，就用同一 topic 再 `remember` 一次，形成新版本。
6. **冲突**：v0.1 没有冲突状态。同一主题的不同说法按时间顺序自动演进，历史通过 `history` 查看。

### 5.3 verify.Model 四条铁律
用 `verify.Model<S, A>` 对一个有界抽象状态（2 个 scope、2 个 topic、最多 4 条记忆、可控时钟）做穷举检查，动作包括 `Remember`、`RememberRetry`、`Forget`、`Tick`（时间推进）、`Read`。必须证明：

1. **唯一生效**：只要 `topic` 非空，任意 `(scope, topic)` 至多有 1 条 `active` 记忆。
2. **版本链无环且终止**：沿 `supersedes_id` 前进不会回到已访问节点，且链长不超过记忆总数；`supersedes_id` 只能指向同一 `(scope, topic)` 中更早创建的记忆。
3. **失效不可见**：`brief` 与默认 `recall` 的结果集合中不存在 `superseded`、`expired`、`forgotten` 记忆，也不存在 `expires_at <= now` 的记忆。
4. **并发与幂等不丢数据**：任意交错的写入序列化后，每条成功的 `remember` 都对应一条已持久化记录（新插入或幂等命中已有记录）；重复提交同一请求不增加记录数，也不改变最终 active 记忆；失败的事务不留下部分写入。

实现方式参照 Blood 官方 `verify` 用法：`impl verify.Model<S, A> for M`，在 `check` 中把违反项写入 `broken`，测试中断言 `sp.try_explore(...)` 的 `report.verdict` 为 `verify.Proof.Proved`。`verify` 作为测试依赖：`blood pkg add verify --test`。

### 5.4 首次启动并发
多个进程同时首次运行时，建表全部使用 `IF NOT EXISTS`，并在 `transaction_immediate` 中执行；任何一方看到已存在的 schema 都直接继续。

---

## 6. CLI 功能规范

### 6.1 命令

| 命令 | 作用 |
| --- | --- |
| `membox` | 不带参数：人类可读地列出当前 repo + global 的 active 记忆（等同 `brief`，给人看） |
| `membox remember "<note>" [--topic <topic>] [--global] [--tag <tag>]... [--ttl <duration>] [--agent <name>]` | 记住或演进一条记忆 |
| `membox recall "<query>" [--limit <n>] [--global-only \| --repo-only]` | 有界关键词检索 |
| `membox forget <id>` | 软删除 |
| `membox history <id-or-topic>` | 查看某条记忆或某个 topic 的演进链（按时间顺序，含各版本状态） |
| `membox mcp` | 以 stdio 启动 MCP Server |
| `membox --version` / `membox --help` | 版本与帮助 |

通用参数：`--json` 输出机器可读 JSON；`--db <path>` 覆盖数据库路径（优先级高于 `MEMBOX_DB`）。

参数约定：
- `--ttl` 接受 `<n>m`、`<n>h`、`<n>d`、`<n>w`，例如 `30m`、`12h`、`7d`、`2w`；非法格式为用法错误。
- `--tag` 可重复。
- `topic` 规范化：去首尾空白、转小写、长度 1–64 字节，只允许字母、数字、`-`、`_`、`.`、`/`；CJK 字符允许。

### 6.2 人类可读输出示例

```text
membox  repo:3f9a1c2b7d4e5f60  +  global

repo
  mb_8c1d2e3f4a5b6c7d  deploy-branch   Deploy from the release branch only.        [opencode, 2d ago]
  mb_1a2b3c4d5e6f7a8b  -               Local tests need Postgres on port 5433.     [claude-code, 5h ago]

global
  mb_0f1e2d3c4b5a6978  commit-style    Write commit messages in English.           [codex, 9d ago]

3 active memories
```

### 6.3 `--json` 输出契约
成功：

```json
{
  "ok": true,
  "command": "remember",
  "data": {
    "id": "mb_8c1d2e3f4a5b6c7d",
    "scope": "repo:3f9a1c2b7d4e5f60",
    "topic": "deploy-branch",
    "note": "Deploy from the release branch only.",
    "tags": ["deploy"],
    "status": "active",
    "supersedes_id": "mb_00112233445566aa",
    "superseded_id": "mb_00112233445566aa",
    "unchanged": false,
    "source_agent": "opencode",
    "created_at": 1798612800000,
    "expires_at": null
  }
}
```

失败：

```json
{
  "ok": false,
  "command": "forget",
  "error": { "code": "not_found", "message": "memory not found: mb_ffffffffffffffff" }
}
```

`recall` 的 `data`：

```json
{
  "query": "deploy branch",
  "results": [
    {
      "id": "mb_8c1d2e3f4a5b6c7d",
      "scope": "repo:3f9a1c2b7d4e5f60",
      "topic": "deploy-branch",
      "note": "Deploy from the release branch only.",
      "tags": ["deploy"],
      "created_at": 1798612800000
    }
  ],
  "truncated": false
}
```

### 6.4 退出码

| 退出码 | 含义 |
| --- | --- |
| 0 | 成功（包括幂等无变化） |
| 1 | 一般错误（IO、数据库损坏等） |
| 2 | 用法错误（未知命令、参数非法、空 note、空 query） |
| 3 | 未找到（`forget` / `history` 的目标不存在） |
| 4 | 数据库忙，重试后仍失败 |

---

## 7. MCP Server 工具面规范

`membox mcp` 通过 stdio 提供 4 个工具，基于 `mcp.Session` + `mcp.stdio.Runner`。工具名不加前缀，客户端通常会自行加上 server 名。

### 7.1 `brief`（招牌功能）
Agent 在会话开始时调用一次，无需猜搜索词，即可拿到当前项目与全局的高信号简报。

参数：

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `max_bytes` | integer | 4096 | 返回文本的 UTF-8 字节上限，范围 512–8192，超出范围按边界截取 |
| `max_items` | integer | 30 | 条数上限，范围 1–50 |

选取与排序：
1. 只取当前 repo 与 `global` 的 active 且未到期记忆。
2. 先列 repo，再列 global；每组内有 topic 的在前，然后按 `created_at` 降序。
3. 逐条加入，直到达到 `max_items` 或再加一条会超过 `max_bytes`；按 UTF-8 字符边界截断，绝不切断多字节字符。
4. 若有省略，末尾追加一行 `(+N more, use recall)`，该行计入字节预算。

返回 `structuredContent`：

```json
{
  "repo_scope": "repo:3f9a1c2b7d4e5f60",
  "items": [
    { "id": "mb_8c1d2e3f4a5b6c7d", "scope": "repo:3f9a1c2b7d4e5f60", "topic": "deploy-branch", "note": "Deploy from the release branch only." }
  ],
  "omitted": 0,
  "bytes": 312
}
```

同时在 `content` 中给出同样内容的紧凑文本，便于直接注入上下文。

### 7.2 `remember`
统一的创建或演进。

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `note` | string | 是 | 一句记忆，1–2000 字节 |
| `topic` | string | 否 | 同 `(scope, topic)` 的 active 记忆会被自动取代 |
| `scope` | string | 否 | `repo`（默认）或 `global` |
| `tags` | string[] | 否 | 最多 10 个 |
| `ttl` | string | 否 | 同 CLI `--ttl` 格式 |

返回：`id`、`scope`、`topic`、`status`、`superseded_id`（若取代了旧记忆）、`unchanged`、`expires_at`。

### 7.3 `recall`

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `query` | string | 必填 | 关键词，支持中文 |
| `scope` | string | `all` | `all`（当前 repo + global）、`repo`、`global` |
| `limit` | integer | 8 | 范围 1–20 |

硬上限：返回文本最多 4096 字节；单条 `note` 超过 400 字节时截断并在末尾加 `...`，同时返回完整内容的 `id`。返回 `results` 与 `truncated`。

### 7.4 `forget`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 是 | 记忆 id |

软删除，返回 `id`、`status: "forgotten"`、`unchanged`。

### 7.5 错误处理
- 参数非法：返回 `isError: true` 的工具结果，消息说明哪个参数不合法。
- `mcp.Schema` 只校验 JSON 语法和顶层 `"type": "object"`，**参数类型、范围、必填项必须由 membox 自己校验**。
- 数据库忙：重试后仍失败时返回 `isError: true`，消息为 `database busy, retry`。

### 7.6 客户端接入示例

```json
{
  "mcp": {
    "membox": {
      "type": "local",
      "command": ["membox", "mcp"],
      "environment": { "MEMBOX_AGENT": "opencode" }
    }
  }
}
```

不同客户端的配置格式不同，以上仅为 OpenCode 风格示意；接入时以各客户端文档为准。建议在 Agent 规则文件中加一句：会话开始先调用 `membox` 的 `brief`，学到可复用的结论时调用 `remember` 并尽量带上 `topic`。

---

## 8. 工程结构建议

```text
membox/
  package.blood
  PRD.md
  README.md
  src/
    main.blood          entry, CLI dispatch
    cli.blood           argument parsing, human and JSON output
    paths.blood         db path, scope detection
    store.blood         bsqlite access, schema, transactions
    search.blood        CJK bigrams, FTS query building
    model.blood         pure state transitions (shared by store and verify model)
    budget.blood        byte-budget truncation on UTF-8 boundaries
    mcp_server.blood    mcp.Session loop and 4 tools
  tests/
    *_tests.blood
    model_tests.blood   verify.Model invariants
    holdout/            acceptance fixtures, not shown to the coding agent in advance
```

`package.blood` 依赖 `bsqlite`、`mcp`、`mcp.stdio`，测试依赖 `verify`。依赖写法以 `blood new` 生成的模板和 `blood pkg add <name> --dry-run` 为准。

核心状态转换（remember / forget / expire）写成不依赖 IO 的纯函数放在 `model.blood`，存储层调用它，`verify.Model` 也复用同一套规则，避免"模型证明的"和"实际执行的"不是一回事。

---

## 9. Blood v0.0.27 能力核实记录

核实来源：`omarchy-dev` 上已安装的 `blood 0.0.27`，其发行包自带 skill `~/.blood/default/share/skill/pkg.sig`；以及本机 `/workspace/research/blood-lang/repo` 中的包文档与测试（`dev` 分支，调研记录标注对应当前版本）。

| 能力 | 结论 | 依据 |
| --- | --- | --- |
| `bsqlite` 文件格式 | 纯 Blood 实现的 SQLite 3 读写器，文件格式兼容 SQLite 3 | `pkg/bsqlite/README.md` |
| FTS5 | 支持；支持默认内容表、`content=''`、外部内容表 | README "Supported" 列表与 `pkg/bsqlite/fts5/` |
| `bm25()` | 支持，可带列权重 | `fts5/bm25_tests.blood` |
| 分词器 | 仅 `[porter] [unicode61 [remove_diacritics 0\|1\|2]]`；`trigram` 返回 `Unsupported` | `fts5/fts5.blood` 注释、`fts5_tests.blood` |
| FTS `prefix=` 选项 | 不支持；但查询语法中的前缀 `term*` 可用 | README、`batch_tests.blood` |
| WAL | 支持 `PRAGMA journal_mode=WAL`；POSIX 上多写者共享 | README "Locking"、`wal_restart_tests.blood` |
| 忙等待 | `Database.set_busy_timeout(timeout)`；错误类型含 `Error.Busy` | `pkg.sig` |
| 事务 | `Database.transaction` 与 `Database.transaction_immediate` | `pkg.sig` |
| 参数绑定 | `query_params` / `exec_params`，`?` 占位 | `pkg.sig` |
| 部分索引 | 未在文档中确认，需实现时验证 | — |
| `WITH RECURSIVE` | 不支持；版本链遍历在应用层循环完成 | README "Unsupported" |
| SQL 时钟 | 设置前停在固定时间；时间戳由应用传入 | README |
| MCP 服务端 | `mcp.Session` + `mcp.Catalog` + `mcp.Tool`，stdio 传输 `mcp.stdio.Runner` | `pkg/mcp/README.md`、`pkg.sig` |
| MCP 协议版本 | `2025-06-18`、`2025-11-25`、`2026-07-28`，兼容新旧握手 | `pkg/mcp/README.md` |
| MCP 结构化结果 | `Tool.Result.structured`、`outputSchema`、`isError` | `pkg.sig` |
| MCP 成熟度 | `references/packages.md` 标注 `mcp` 系列为 early | skill `references/packages.md` |
| `verify.Model` | `init` / `actions` / `step` / `check`，`verify.spec(...).try_explore(...)` | `pkg.sig`、本地实测报告 |
| 属性测试 | `test "..." (seed: u64, mut random: std.Tape)` | 本地实测报告 |
| 风险 | pre-alpha，1.0 前不保证兼容；TLS 与加密未审计；避免 C FFI | v0.0.27 版本说明 |

Windows 注意：bsqlite 文档说明 Windows 上写者持有独占主文件锁直到关闭，多 Agent 并发写会更容易遇到锁竞争；v0.1 不把 Windows 列为目标平台。

---

## 10. 给 OpenCode 的工程与验收门禁

### 10.1 Blood 开发纪律
1. 写代码前先运行 `blood guide`、`blood map --sig 'std.*'`、`blood map --sig 'bsqlite.*'`、`blood map --sig 'mcp.*'`，并阅读 `~/.config/opencode/skills/blood/SKILL.md`（即发行包自带 skill）。不要凭记忆猜语法，不要使用 GitHub `dev` 分支上更新的写法。
2. 文件系统、时钟、随机数、stdio 通过 `needs` 声明，测试中用 `provide { std.sys.MemFs }` 等替换，保证测试不污染真实 `~/.local/share/membox`。
3. 所有 SQL 使用参数绑定，绝不拼接用户输入。
4. 每完成一个小步骤就运行 `blood check && blood lint && blood test`，三者全部通过才算完成；部分所有权问题可能只在 `test` 阶段暴露。
5. 命令与代码中不写中文字符；面向用户的文档可以用中文。
6. 小步提交，每个阶段一个 commit。

### 10.2 性能基线（在 `omarchy-dev` 上测量并记录）
- `membox`（无参数）与 `membox recall` 在 10,000 条记忆的库上，端到端耗时 p95 < 50 ms（含进程启动）。
- `membox mcp` 启动到可响应首个请求 < 100 ms。
- `brief` 在任何库规模下返回不超过请求的 `max_bytes`。
- 8 个并发写进程、每个 100 次 `remember`，0 次数据丢失，最终满足唯一生效铁律。

### 10.3 属性测试要点（PBT）
- 任意 `remember` 序列后，每个 `(scope, topic)` 至多一条 `active`。
- 任意操作序列后，`history` 链无环，且与 `supersedes_id` 一致。
- 任意操作序列后，`brief` / `recall` 结果全部为 `active` 且未到期。
- 同一 `remember` 请求重复 1–5 次，结果 id 相同，记录数不变。
- 任意 `max_bytes` 下，`brief` 与 `recall` 输出字节数不超预算，且是合法 UTF-8。
- CJK 二元切分：对随机中文串，切分后再拼接可还原原文顺序；查询子串能命中包含该子串的 note。
- FTS 查询构造：任意输入（含引号、`AND`、`OR`、`NOT`、`*`、括号）都不会导致 FTS5 语法错误。

### 10.4 Holdout 验收场景
这些场景由 Scott 保留，实现完成后再执行：
1. **中文检索**：写入一条包含中文短语的 note，再用该短语中间的两字子串查询，均能命中。
2. **中英混合**：写入一条中英混合的 note，分别用其中的英文词和中文子串查询，均能命中。
3. **主题演进**：依次 remember topic `deploy-branch` 的三条不同 note，`brief` 只出现最后一条，`history deploy-branch` 按顺序显示三条及状态。
4. **幂等重试**：同一 note + topic 连续写三次，只有一条记录。
5. **并发写入**：多个进程同时对同一 topic 写入不同 note，结束后只有一条 active，所有写入都在 history 中。
6. **TTL 边界**：`--ttl 1m`，到期前可见，到期后 `brief` 与 `recall` 均不可见；到期后同 topic 再写入成功且版本链连续。
7. **软删**：`forget` 后不再出现；重复 `forget` 成功；`history` 仍可见并标记 `forgotten`。
8. **超预算截断**：写入大量长中文记忆，`brief` 设置 `max_bytes: 512`，输出不超 512 字节、无乱码、带省略提示。
9. **零配置**：删除 `~/.local/share/membox` 后直接运行 `membox`，自动建库并输出空列表，退出码 0。
10. **worktree**：同一仓库的两个 git worktree 中写入的 repo 记忆互相可见。
11. **MCP 兼容**：分别用支持 `2025-06-18` / `2025-11-25` 握手的客户端连接 `membox mcp`，`tools/list` 返回恰好 4 个工具。
12. **stdout 干净**：`membox mcp` 运行期间 stdout 每一行都是合法 JSON-RPC。

---

## 11. 版本路线图

| 版本 | 内容 |
| --- | --- |
| **v0.1 MVP** | 零配置本地库；scope 自动识别；`remember` 自动演进；`brief` / `recall` / `forget` / `history`；stdio MCP 4 工具；中文二元检索；`verify.Model` 四条铁律；PBT |
| **v0.2** | 根据真实使用反馈：可选的 `export` / `import`（JSONL）、按 tag 过滤、`history` 的 JSON 输出、更多客户端接入说明（Claude Code、Codex、Cursor、Pi）、Linux/macOS 预编译二进制 |
| **v0.3 开源发布** | 公开仓库、英文 README、安装脚本、与现有 Agent 记忆方案的对比、基准数据、贡献指南；评估是否需要跨机器同步（仍坚持本地优先） |

---

## 12. OpenCode 分阶段开工指引

1. **阶段 0：能力验证（spike）**
   - `blood new membox`，加入 `bsqlite`。
   - 验证：建库、`PRAGMA journal_mode=WAL`、FTS5 建表与 `bm25` 查询、部分唯一索引是否支持、中文在 `unicode61` 下的分词结果。
   - 把结论写进 `README.md` 的 "Verified on Blood 0.0.27" 小节。
2. **阶段 1：核心模型**
   - 实现 `model.blood` 纯状态转换；加入 `verify` 测试依赖，完成四条铁律的模型检查。
3. **阶段 2：存储与零配置**
   - 路径、自动建库、scope 识别（含 worktree）、WAL、busy timeout、事务与重试、FTS 维护、CJK 二元切分。
4. **阶段 3：CLI**
   - `membox`、`remember`、`recall`、`forget`、`history`、`--json`、退出码。
5. **阶段 4：MCP**
   - `membox mcp`，4 个工具，参数自校验，字节预算截断，stdout 只出协议帧。
6. **阶段 5：验收**
   - `blood check && blood lint && blood test` 全绿；跑 PBT；测量性能基线；交由 Scott 执行 holdout 场景。
