# membox 产品功能定义（PRD v0.1）

> 目标读者：Scott，以及在 `omarchy-dev` 上用 **OpenCode + Blood v0.0.27** 实现 membox 的编码 Agent。
> 本文所有命令、JSON、SQL、标识符和代码片段均为英文，不含中文字符。
> 本版已采纳 Steve Jobs 式产品评审的全部意见：去掉 `tags` 与 TTL，人类界面不出现内部 ID 和哈希，防止 topic 漂移，让 `brief` 有取舍，并用 `membox connect` 做到真正的零配置。实现决策见 `docs/adr/`，术语见 `GLOSSARY.md`。

---

## 0. 一句话

**One brain for all your coding agents — zero setup, zero bloat, zero stale junk.**
所有编码 Agent 共用的一个大脑：零配置、零臃肿、零过期垃圾。

人只需要记住一件事：装好后运行一次 `membox connect`。
Agent 只需要记住四个动作：**brief**（开场简报）、**remember**（记住）、**recall**（回想）、**forget**（忘记）。

---

## 1. The First 60 Seconds（最初 60 秒）

```sh
membox connect
```

```text
membox connect

Found 4 coding agents:
  [x] OpenCode       ~/.config/opencode/opencode.json
  [x] Claude Code    ~/.claude.json
  [x] Codex          ~/.codex/config.toml
  [x] Cursor         ~/.cursor/mcp.json
  [ ] Pi             not installed

Register "membox mcp" with these 4 agents? [Y/n] y

  OpenCode       backed up to ~/.config/opencode/opencode.json.membox-bak.20261230-153000   connected
  Claude Code    backed up to ~/.claude.json.membox-bak.20261230-153000                    connected
  Codex          backed up to ~/.codex/config.toml.membox-bak.20261230-153000              connected
  Cursor         backed up to ~/.cursor/mcp.json.membox-bak.20261230-153000                connected

Add this line to each agent's instruction file (AGENTS.md / CLAUDE.md)? [Y/n] y
  At session start, call the membox "brief" tool and follow what it says.

Done. Start any agent in a project and it will open with your brief.
```

之后不需要 `init`，不需要配置文件，不需要建库。第一次有 Agent 或人调用 membox 时，数据库自动创建。

---

## 2. The Opening Brief（开场简报）

Agent 在会话开始时调用一次 `brief`，不需要猜搜索词，就能拿到这个项目和全局最重要的记忆。人在终端里直接运行 `membox`，看到的是同一份内容。

```sh
membox
```

```text
membox   repo: membox   +  global

 #  topic              note                                              source        age   scope
 1  * release-process  Tag releases only from main after CI is green.     opencode      12d   repo
 2  * commit-style     Write commit messages in English.                  codex         9d    global
 3    deploy-branch    Deploy from the release branch only.               claude-code   2d    repo
 4    test-db          Local tests need Postgres on port 5433.            codex         5h    repo
 5    shell-snippets   Keep shell commands free of Chinese characters.    opencode      6d    global
 6    -                Parser rewrite lives on branch parser-v2.          cursor        1d    repo

* = pinned    6 active memories
Topics in use: release-process, commit-style, deploy-branch, test-db, shell-snippets
```

这份输出体现了三条体验原则：
- **没有哈希，没有内部 ID。** 仓库显示真实名字 `membox`，条目用列表序号 `1`、`2` 指代。
- **有取舍。** 置顶（`*`）的核心规则永远排在最前，不会被最近的琐碎笔记挤出简报。
- **共享词汇。** 末尾列出正在使用的 topic，所有 Agent 自然收敛到同一套 topic 名称。

要忘记或追溯某条记忆，直接用 topic 或序号：

```sh
membox forget test-db
membox history deploy-branch
membox history 2
```

---

## 3. 产品定位

### 3.1 痛点
Scott 同时使用 OpenCode、Pi、Claude Code、Codex、Cursor。在一个 Agent 里踩过的坑、定下的项目约定，换一个 Agent 就失忆。各家自带的规则文件格式不一、互不相通，旧结论被推翻后也常常留在文件里继续误导 Agent。

### 3.2 目标用户
- 同时使用两个以上编码 Agent 的个人开发者与技术负责人（首要用户：Scott 本人）。
- 在同一台机器上并行运行多个 Agent 或 worktree 的重度用户。
- 开源后：想给 Agent 加一层轻量、本地、可审计共享记忆的开发者。

### 3.3 差异化

| 方案 | 问题 | membox |
| --- | --- | --- |
| 各 Agent 自带 memory / 规则文件 | 各自为政，旧结论不失效 | 一个本地库，所有 Agent 通过同一 MCP 读写 |
| 向量库 / Docker 化 MCP 记忆服务 | 要装运行时和 embedding 模型，启动慢，难审计 | 单个原生二进制，无运行时依赖，毫秒级冷启动 |
| 纯 Markdown 手工维护 | 靠人记得更新，容易堆积过期内容 | 同 topic 自动演进，删除是软删，历史可追溯 |

### 3.4 为什么选 Blood
- 编译为单个原生二进制；`bsqlite` 与 `mcp` 都是纯 Blood 实现，不需要 C 库或 FFI。
- `bsqlite` 支持 SQLite 文件格式、WAL、FTS5 与 `bm25`。
- v0.0.27 的 `mcp` 提供 stdio MCP 服务端，兼容新旧协议版本。
- `verify.Model` 能对状态机做穷举检查；`std.Tape` 属性测试能压并发与边界输入。

---

## 4. 设计原则与 v0.1 不做的事

### 4.1 原则
1. **零配置**：一次 `membox connect`，之后无需任何设置。
2. **四个动作**：brief、remember、recall、forget。
3. **系统负责去旧**：同 topic 的新记忆自动取代旧记忆；删除是软删。
4. **系统负责收敛**：写入时提示相似的已有 topic，简报展示正在使用的 topic。
5. **简报有取舍**：置顶优先，其次是常用的 topic 规则，最后是零散笔记。
6. **人看名字，机器看 ID**：人类界面只出现仓库名、topic 和序号。
7. **永不撑爆上下文**：所有返回都有条数与字节硬上限，截断显式标记。
8. **确定性**：不调用 LLM，不做 embedding。
9. **stdout 干净**：`membox mcp` 的 stdout 只输出协议帧，日志写 stderr。

### 4.2 v0.1 不做
- 不做 `init`。
- 不做 `tags`。
- 不做 TTL、`expires_at` 或 `expired` 状态。
- 不做人工冲突收件箱或 `conflicts` 命令；不做独立的 `supersede` 命令。
- 不做 `export` / `import` / `stats` / `gc`。
- 不做向量 embedding、语义检索、LLM 自动抽取。
- 不做云同步、多机同步、HTTP MCP。
- 不做物理删除与恢复。
- 不碰 TLS、加密、JWT；不用 C FFI（`bsqlite.cabi`）；不用 `mcp.http` / `mcp.oauth`。
- 不做 Windows 专项适配；目标平台为 Linux（`omarchy-dev`）与 macOS。

---

## 5. 作用域与数据库

### 5.1 数据库位置
- 默认 `~/.local/share/membox/membox.db`（Linux 与 macOS 一致）；`MEMBOX_DB` 或 `--db <path>` 可覆盖。
- 首次运行自动创建目录、建库、建表。多个进程同时首次启动必须安全：建表全部使用 `IF NOT EXISTS`，并在 `transaction_immediate` 中执行。

### 5.2 作用域
- 内部 scope 键：`global` 或 `repo:<id>`，只在数据库和机器接口中使用。
- 人类可读标签 `scope_label`：`global`，或仓库的真实名字。
- 识别规则：
  1. 从当前目录向上找最近的 `.git`（目录或 worktree 的 `.git` 文件）。
  2. worktree 通过 `gitdir:` 与 `commondir` 找到主仓库，使同一仓库的多个 worktree 共享 scope。
  3. `id` 为主仓库根目录真实路径的稳定哈希前 16 位十六进制。
  4. `scope_label` 优先取 `origin` remote URL 的仓库名（去掉 `.git`），没有 remote 时取主仓库根目录名。remote 从 `.git/config` 读取，不调用外部 `git` 进程。
  5. 找不到 `.git` 时以当前目录真实路径生成 `repo:<id>`，`scope_label` 为该目录名。
- 两个不同仓库同名时，内部 scope 仍然不同；人类界面在必要时附加父目录名区分。

### 5.3 来源 Agent
`MEMBOX_AGENT` 写入 `source_agent`，未设置时为 `unknown`。`membox connect` 会为每个客户端设置对应的值。

---

## 6. 数据模型

### 6.1 字段
一条记忆的内容就是 `note` 加可选的 `topic`。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | TEXT PRIMARY KEY | 内部 ID，形如 `mb_` + 16 位小写十六进制；只出现在 `--json` 与 MCP 中 |
| `scope` | TEXT NOT NULL | 内部 scope 键 |
| `scope_label` | TEXT NOT NULL | 人类可读的仓库名或 `global` |
| `topic` | TEXT NULL | 可选主题锚点，如 `deploy-branch`；规范化为小写、去首尾空白 |
| `note` | TEXT NOT NULL | 一句清楚的记忆，UTF-8，1–2000 字节 |
| `pinned` | INTEGER NOT NULL | 0 或 1，默认 0 |
| `recall_count` | INTEGER NOT NULL | 被 `recall` 返回或经 topic 演进的次数，默认 0 |
| `status` | TEXT NOT NULL | `active` / `superseded` / `forgotten` |
| `supersedes_id` | TEXT NULL | 本条取代的上一条记忆 |
| `source_agent` | TEXT NOT NULL | 写入来源 |
| `created_at` | INTEGER NOT NULL | Unix 毫秒 |

### 6.2 Schema

```sql
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
  id TEXT PRIMARY KEY,
  scope TEXT NOT NULL,
  scope_label TEXT NOT NULL,
  topic TEXT,
  note TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
  recall_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK (status IN ('active', 'superseded', 'forgotten')),
  supersedes_id TEXT REFERENCES memories(id),
  source_agent TEXT NOT NULL DEFAULT 'unknown',
  created_at INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_active_topic
  ON memories(scope, topic)
  WHERE topic IS NOT NULL AND status = 'active';

CREATE INDEX IF NOT EXISTS ix_scope_status ON memories(scope, status, created_at);
CREATE INDEX IF NOT EXISTS ix_supersedes ON memories(supersedes_id);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
  topic, note, cjk,
  tokenize = 'unicode61'
);
```

- `ux_active_topic` 是"同一 `(scope, topic)` 最多一条 active"的数据库级兜底。实现第一步必须验证 bsqlite v0.0.27 是否支持部分索引；若不支持，在 `BEGIN IMMEDIATE` 写事务内先查后写，并在 README 记录。
- `memories_fts` 由应用在同一事务内维护，只有 `active` 记忆进入 FTS；`memories_fts.rowid` 对应 `memories.rowid`。
- `cjk` 列存放中文等无空格文字的二元切分结果。

### 6.3 检索
已核实：bsqlite v0.0.27 支持 FTS5 与 `bm25()`，分词器只有 `unicode61` 与 `porter`，`trigram` 返回 `Unsupported`；**MATCH 中只支持引号词、`AND` 与尾部 `*`，`OR` / `NOT` / `NEAR` / 括号 / 列过滤返回 `Unsupported` 或 `Sql`**（见 ADR-0001）。`unicode61` 把连续汉字当作一个 token，所以中文子串检索需要应用层切分：
1. 写入时，对 `topic` 与 `note` 中每段连续 CJK 字符生成相邻二元组，空格连接后写入 `cjk`；单字保留为单字。
2. 查询时做同样处理，拉丁词按空白切分；每个词项包成 FTS5 短语并转义内部双引号，拉丁词末项追加 `*`。
3. 不生成单条 `OR` 查询：每个词项分别执行参数化 `MATCH ?`，在应用层按 `rowid` 归并并保留最小 `bm25` rank；单字 CJK 词项额外用参数化 `LIKE` 兜底（完整算法见 ADR-0001）。
4. 排序用合并后的 `bm25` rank 升序，同分按 `created_at` 降序，再按 `id` 升序。
5. 只取 `status = 'active'` 的行。

```sql
-- One query per term; membox merges rowids by minimum rank in application code.
SELECT m.id, m.scope, m.scope_label, m.topic, m.note, m.pinned, m.created_at,
       bm25(memories_fts) AS rank
FROM memories_fts
JOIN memories m ON m.rowid = memories_fts.rowid
WHERE memories_fts MATCH ?
  AND m.status = 'active'
  AND m.scope IN (?, 'global')
ORDER BY rank ASC, m.created_at DESC, m.id ASC
LIMIT ?;
```
（外部 `sqlite3` 可直接用 `OR` 语法检查数据库；membox 自身代码不发送 `OR`/`NOT`/`NEAR`/列过滤。）

### 6.4 并发
- 建库时执行 `PRAGMA journal_mode=WAL;`。
- 每个连接调用 `Database.set_busy_timeout`，默认 5000 ms。
- 写操作用 `Database.transaction_immediate`；`recall_count` 的递增也在写事务中完成。
- `Error.Busy` 时指数退避重试，最多 5 次；仍失败则报错，绝不部分写入。
- 时间戳由应用通过 `std.sys.Clock` 取得后作为参数写入，不依赖 SQL 的 `'now'`。

---

## 7. 写入、演进与 topic 收敛

### 7.1 remember 规则
1. **带已有 active topic**：
   - `note` 与 `pinned` 都相同：幂等重试，返回原记忆，`unchanged: true`。
   - `note` 相同但 `pinned` 不同：原地更新 `pinned`，不产生新版本。
   - `note` 不同：旧行置 `superseded` 并移出 FTS；插入新 active 行，`supersedes_id` 指向旧行；新行继承旧行的 `pinned`（除非显式指定），`recall_count` = 旧行 `recall_count` + 1。
2. **带全新 topic**（该 scope 中没有同名 active topic）：插入新行；若该 topic 最近一条是 `forgotten`，`supersedes_id` 指向它。然后执行 7.2 的相似度检查。
3. **不带 topic**：若同 scope 已有 `note` 完全相同的 active 行，幂等返回；否则插入新行，并执行 7.2 的相似度检查。
4. `--pin` / `pin: true` 置顶；`--unpin` / `pin: false` 取消置顶。

### 7.2 防止 topic 漂移
当 `remember` 不带 topic，或带的是该 scope 中尚不存在的新 topic 时（实现细节见 ADR-0003）：
1. 从新 `note`（加上新 topic 名，如有）按同一套 CJK 二元切分与拉丁分词得到词项；按 topic 词项优先、其余词项按字节长度降序的确定性顺序，最多探测 2 个词项做 FTS-only 查询（不 JOIN scope，取 top-K rowid 后按主键补全并按同一 scope、`status='active'` 过滤），合并去重，最多取 5 条候选。
2. 对每条候选计算相似度：完整词项集合中出现在候选 `topic` 或 `note` 里的比例（ASCII 大小写折叠）。
3. 相似度达到阈值（默认 0.5，可用常量调整）的候选进入返回结果的 `similar_topics`，每项包含 `topic`、`note`、`scope_label`、`similarity`，有 topic 的排在前面，再按 similarity 降序。
4. 写入照常完成，不阻塞；调用方看到提示后可以决定：`forget` 刚写入的那条，改用已有 topic 重新 `remember`。目标是在 10k 库上额外耗时 < 10 ms。
5. 人类输出中同样提示，例如：

```text
remembered  (repo: membox)
  deployment-branch   Ship only from the release branch.

Similar memories already exist:
  deploy-branch       Deploy from the release branch only.
Tip: reuse an existing topic so all agents share one name.
```

### 7.3 forget 与 history 的目标解析
`forget <target>` 与 `history <target>` 按以下顺序解析 `target`（见 ADR-0004）：
1. 纯数字：当前裸 `membox` 显示列表（与 MCP `brief` 相同默认上限与排序，见 §8）中的 1-based 序号。
2. 以 `mb_` 开头且存在的内部 ID：供 `--json` 与 MCP 机器调用。
3. 其他：当作 topic 名。先在当前 repo 找该 topic 的 active 记忆，没有再找 `global`；`history` 在没有 active 记忆时仍可显示该 topic 的历史链。
4. 找不到：退出码 3，并提示运行 `membox` 查看列表。

`forget` 把目标置为 `forgotten` 并移出 FTS；对已 forgotten 的记忆重复调用返回成功且 `unchanged: true`。

### 7.4 状态
- `active`：生效。
- `superseded`：被同 topic 的新记忆取代。
- `forgotten`：被软删除。
- `superseded` 与 `forgotten` 是终态。要恢复旧结论，用同一 topic 再 `remember` 一次。
- v0.1 没有冲突状态：同一 topic 的不同说法按时间顺序自动演进。

---

## 8. brief 的排序与预算

`brief` 不是简单的按时间倒序截断。候选为当前 repo 与 `global` 的 active 记忆，按三层排列（ADR-0004）：

1. **置顶的核心规则**：`pinned = 1`，按 `created_at` 降序。
2. **有 topic 的规则**：未置顶且 `topic` 非空。信号分 = `recall_count` + 版本链深度（该 topic 历史上被演进的次数）。按信号分降序，同分按 `created_at` 降序。
3. **零散笔记**：`topic` 为空，按 `created_at` 降序。

其他规则：
- **层为主序**；同一层内当前 repo 的记忆排在 `global` 之前，最终同分按 `id` 升序。
- 裸 `membox` 与 MCP `brief` 使用相同默认值（`max_bytes = 4096`、`max_items = 30`）、排序和内容文本；`bytes` 为最终文本 UTF-8 字节数且 `<= max_bytes`。
- `recall_count` 在记忆被 `recall` 返回时加 1，在经 topic 演进时加 1。
- 预留省略提示行预算；逐条加入完整行直到达到条数上限或再加整行会超预算；对下一条放不下的记忆，将其文本行中的 `note` 按 UTF-8 字符边界截断并加 `...` 后纳入（若剩余空间足够容纳最小前缀），然后停止；结构化结果中的该项保留完整 `note`。
- 因为置顶与高信号规则排在前面，最近的琐碎笔记不会把核心规则挤出窗口。
- 末尾附上正在使用的 topic 列表（`topics_in_use`：已纳入项的不同 topic，按首次出现顺序），受同一字节预算约束。
- 有省略时追加 `(+N more, use recall)`，计入预算。
- MCP 数值参数越界或类型错误（含非整数）返回 `isError: true`，不做静默 clamp。

版本链深度通过沿 `supersedes_id` 在应用层循环计算（bsqlite 不支持 `WITH RECURSIVE`）。

---

## 9. CLI 规范

### 9.1 命令

| 命令 | 作用 |
| --- | --- |
| `membox connect [--dry-run] [--yes]` | 检测本机 Agent，备份并接入 `membox mcp`，可选追加开场调用 `brief` 的说明 |
| `membox` | 显示当前 repo + global 的简报（人类可读；与 MCP `brief` 相同默认上限与排序） |
| `membox remember "<note>" [--topic <topic>] [--global] [--pin \| --unpin] [--agent <name>]` | 记住或演进一条记忆 |
| `membox recall "<query>" [--limit <n>] [--global-only \| --repo-only]` | 有界关键词检索 |
| `membox forget <target>` | 软删除；`target` 为 topic、序号或内部 ID |
| `membox history <target>` | 查看演进链；`target` 同上 |
| `membox mcp` | 以 stdio 启动 MCP Server |
| `membox --version` / `membox --help` | 版本与帮助 |

通用参数：`--json`、`--db <path>`。

`topic` 规则：去首尾空白、转小写，1–64 字节；允许字母、数字、`-`、`_`、`.`、`/` 与 CJK 字符。纯数字 topic 不允许，以免与序号混淆。

### 9.2 membox connect
完整客户端格式与安全策略见 ADR-0005：
1. 检测已安装的 Agent：OpenCode、Pi、Claude Code、Codex、Cursor（二进制在 PATH 或配置目录/文件存在）；尊重 `OPENCODE_CONFIG`、`PI_CODING_AGENT_DIR`、`CLAUDE_CONFIG_DIR`、`CODEX_HOME`。
2. `--dry-run`：只打印将要修改的文件、脱敏配置片段和备份路径，不做任何修改。
3. 已注册且 command/args/env 一致时跳过（无修改也不备份）；否则对已存在的文件先备份为 `<file>.membox-bak.<YYYYMMDD-HHMMSS>`（本地时间）。备份保留原 mode，同秒冲突用 `FailIfExists` 安全失败；不存在的配置文件直接创建、无备份。写入用保留权限的 `Fs.write`，不用 `Fs.write_atomic`。
4. 在各客户端的 MCP 配置中注册 `membox mcp`，并设置 `MEMBOX_AGENT`：OpenCode 写入 `mcp.servers.membox`（V2 规范，保留旧 `mcp.<other>`）；Pi/Claude Code/Cursor 写入 `mcpServers.membox`；Codex 用 `toml` 包写 `[mcp_servers.membox]` 与 `.env` 并保留注释/格式。JSON 用严格解析 + 字节区间插入；JSONC（注释/尾逗号）在 v0.1 不解析、不改文件并报错跳过。
5. 询问是否在各 Agent 的说明文件（`AGENTS.md`、`CLAUDE.md` 或 Cursor 规则文件）末尾追加一行：

```text
At session start, call the membox "brief" tool and follow what it says.
```

OpenCode/Pi/Claude Code/Codex 的现有全局文件若含 magpie 标记（`<!-- magpie:begin`），跳过修改并提示把该行加入 magpie Library；Cursor 写入/更新 `~/.cursor/rules/membox.mdc`（frontmatter `alwaysApply: true`）。
6. `--yes` 跳过所有询问；Cursor 写入后提示可能需要 `cursor-agent mcp enable membox`。
7. 手动配置方式见附录 A。

### 9.3 人类可读输出
- 不显示内部 ID 与 `repo:<hash>`，只显示 `scope_label`、topic、pinned 标记与（简报中的）序号。
- `recall` 结果不带跨命令数字目标；数字目标只对应当前裸 `membox` 列表（ADR-0004）。

```text
recall "release"

 topic              note                                              scope
 * release-process  Tag releases only from main after CI is green.     membox
   deploy-branch    Deploy from the release branch only.               membox

2 results
```

### 9.4 `--json` 契约
机器接口包含内部 `id`。

```json
{
  "ok": true,
  "command": "remember",
  "data": {
    "id": "mb_8c1d2e3f4a5b6c7d",
    "scope": "repo:3f9a1c2b7d4e5f60",
    "scope_label": "membox",
    "topic": "deployment-branch",
    "note": "Ship only from the release branch.",
    "pinned": false,
    "status": "active",
    "supersedes_id": null,
    "superseded_id": null,
    "unchanged": false,
    "source_agent": "opencode",
    "created_at": 1798612800000,
    "similar_topics": [
      {
        "topic": "deploy-branch",
        "note": "Deploy from the release branch only.",
        "scope_label": "membox",
        "similarity": 0.67
      }
    ]
  }
}
```

失败：

```json
{
  "ok": false,
  "command": "forget",
  "error": { "code": "not_found", "message": "no active memory matches target: test-db" }
}
```

### 9.5 退出码

| 退出码 | 含义 |
| --- | --- |
| 0 | 成功（包括幂等无变化） |
| 1 | 一般错误 |
| 2 | 用法错误 |
| 3 | 目标未找到 |
| 4 | 数据库忙，重试后仍失败 |

---

## 10. MCP 工具面

`membox mcp` 通过 stdio 提供 4 个工具。

### 10.1 `brief`

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `max_bytes` | integer | 4096 | 范围 512–8192；越界或非整数返回 `isError: true` |
| `max_items` | integer | 30 | 范围 1–50；越界或非整数返回 `isError: true` |

按第 8 节排序。返回 `structuredContent`，并在 `content` 中给出同样内容的紧凑文本：

```json
{
  "repo": "membox",
  "items": [
    { "n": 1, "id": "mb_0a1b2c3d4e5f6a7b", "scope": "membox", "topic": "release-process", "note": "Tag releases only from main after CI is green.", "pinned": true },
    { "n": 2, "id": "mb_8c1d2e3f4a5b6c7d", "scope": "membox", "topic": "deploy-branch", "note": "Deploy from the release branch only.", "pinned": false }
  ],
  "topics_in_use": ["release-process", "deploy-branch", "commit-style"],
  "omitted": 0,
  "bytes": 388
}
```

### 10.2 `remember`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `note` | string | 是 | 1–2000 字节 |
| `topic` | string | 否 | 同 `(scope, topic)` 的 active 记忆会被自动取代 |
| `scope` | string | 否 | `repo`（默认）或 `global` |
| `pin` | boolean | 否 | 置顶或取消置顶 |

返回 `id`、`scope_label`、`topic`、`pinned`、`status`、`superseded_id`、`unchanged`、`similar_topics`。

### 10.3 `recall`

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `query` | string | 必填 | 关键词，支持中文 |
| `scope` | string | `all` | `all`、`repo`、`global` |
| `limit` | integer | 8 | 范围 1–20 |

返回文本最多 4096 字节；单条 `note` 超过 400 字节时截断并加 `...`。返回的记忆 `recall_count` 加 1。

### 10.4 `forget`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `target` | string | 是 | topic、序号或内部 ID |

### 10.5 错误
- 参数非法时返回 `isError: true`。
- `mcp.Schema` 只校验 JSON 语法和顶层 `"type": "object"`，参数类型、范围与必填项由 membox 自己校验。
- 数据库忙且重试失败时返回 `database busy, retry`。

---

## 11. verify.Model 三条铁律与并发保证

核心状态转换（remember、forget、pin）写成 `model.blood` 中不依赖 IO 的纯函数，存储层与模型检查共用；`model.blood` 不导入 `verify`，`impl verify.Model` 放在 `tests/model_tests.blood`（test-only 依赖）。用有界抽象状态（2 个 scope、2 个 topic + 无 topic、最多 4 条记忆）穷举，动作包括 `Remember`、`RememberRetry`（与 Remember 同义）、`Pin`、`Forget`、`Read`。

1. **唯一生效**：topic 非空时，任意 `(scope, topic)` 至多有 1 条 `active` 记忆。
2. **版本链无环且终止**：沿 `supersedes_id` 不会回到已访问节点，链长不超过记忆总数；只能指向同一 `(scope, topic)` 中更早的记忆。
3. **失效不可见**：`brief` 与默认 `recall` 的结果中不存在 `superseded` 或 `forgotten` 记忆。

并发与幂等作为第四项保证，用多进程集成测试与属性测试验证：任意交错写入序列化后，每次成功的 `remember` 都对应一条已持久化记录；重复提交同一请求不增加记录数，也不改变最终 active 记忆；失败事务不留下部分写入。

实现方式（已按 v0.0.27 实测 API 校正，见 ADR-0006）：在 `check` 中把违反项写入 `broken`；`verify.spec(m).try_explore(verify.ExploreOptions { name: "membox-model", max_states: .Some(20_000_000), max_depth: .Some(40), deadlock: true })` 返回 `Explored`，断言结果字段 `.verdict is .Proved { .. }`（`Proof.Proved` 携带 `stats: ProofStats` 枚举；无 `report.verdict`）。完整 4-memory 模型约 4.26M 状态 / 89M 边，需显式 `--timeout`，推荐用 `--release` 跑（约 31–37s）；并保留三个不变量的变异测试与空洞控制。`verify` 作为测试依赖：`blood pkg add verify --test`。

---

## 12. 工程结构建议

```text
membox/
  package.blood
  PRD.md
  README.md
  src/
    main.blood
    cli.blood
    connect.blood
    paths.blood
    store.blood
    search.blood
    brief.blood
    model.blood
    budget.blood
    mcp_server.blood
  tests/
```

依赖 `bsqlite`、`mcp`、`mcp.stdio`、`toml`（Codex 配置保注释编辑），测试依赖 `verify`（`blood pkg add verify --test`）。依赖写法以 `blood new` 模板和 `blood pkg add <name> --dry-run` 为准。

---

## 13. Blood v0.0.27 能力核实记录

来源：`omarchy-dev` 上 `blood 0.0.27` 发行包自带 skill 的 `pkg.sig`，以及 `/workspace/research/blood-lang/repo` 的包文档与测试。

| 能力 | 结论 |
| --- | --- |
| `bsqlite` | 纯 Blood 实现的 SQLite 3 读写器，文件格式兼容 SQLite 3；`Database.open` 只读，写用 `open_rw`/`open_rw_trusted`；`Database` 为 linear 类型 |
| FTS5 | 支持建表、`bm25()`、引号词、`AND`、尾部 `*` 前缀；**`OR` / `NOT` / `NEAR` / 括号 / 列过滤返回 `Unsupported`/`Sql`** |
| 分词器 | 仅 `unicode61` / `porter`；`trigram` 返回 `Unsupported` |
| CJK | `unicode61` 将连续汉字当一个 token；应用层 bigram 命中二字子串，单字中间字符需 `LIKE` 兜底 |
| WAL | 支持；POSIX 上多写者共享；`open_rw` 打开新库并发竞争可能先 `database is locked`，需 open+init 重试 |
| 忙等待与事务 | `set_busy_timeout` 在引擎内等待后抛 `Error.Busy`；同一 handle 可重试 `transaction_immediate`；失败回滚无半写 |
| 部分索引 | **支持**；`WHERE topic IS NOT NULL AND status = 'active'` 唯一索引生效 |
| `WITH RECURSIVE` | 不支持；链深度在应用层计算 |
| SQL 时钟 | 设置前停在固定时间，时间戳由应用传入 |
| 无 FFI 权限 | `FsSys`/`Libc` 需要 `.Ffi`；用纯 `Fs.create_dir_mode(0o700)`、`Fs.open_mode_os(0o600)`、`Fs.resolve` 实现 |
| MCP 服务端 | `mcp.Session` + `mcp.Catalog` + `mcp.Tool` + `mcp.stdio.Runner` |
| MCP 协议版本 | `2025-06-18`、`2025-11-25` 握手回显原版本；`2026-07-28` 现代模式 `server/discover`，`initialize` 返回 `-32601` |
| MCP 成熟度 | skill 标注为 early |
| `verify.Model` | `Explored.verdict`、必须传 `ExploreOptions`、`Proof.Proved { stats }`；完整 4-memory 模型需 `max_states` 约 20M（release 31–37s） |
| `connect` | `toml` 可保注释往返编辑；`std.json` 仅严格 JSON（无 JSONC）；OpenCode v2.7 规范为 `mcp.servers` |
| 风险 | pre-alpha；TLS 与加密未审计；避免 C FFI |

---

## 14. 验收门禁

### 14.1 开发纪律
1. 先运行 `blood guide`、`blood map --sig 'bsqlite.*'`、`blood map --sig 'mcp.*'`，阅读发行包自带 skill。
2. IO 通过 `needs` 声明，测试用 `provide { std.sys.MemFs }` 等替换。
3. SQL 全部参数绑定。
4. 完成前 `blood check && blood lint && blood test` 全部通过。
5. 命令与代码中不写中文字符。

### 14.2 性能基线（`omarchy-dev`）
- 10,000 条记忆时 `membox` 与 `membox recall` 端到端 p95 < 50 ms。
- `membox mcp` 启动到可响应首个请求 < 100 ms。
- `remember` 的相似度检查额外耗时 < 10 ms（按 ADR-0003 的受限词项探测实现；若 10k 实测未达标记为阻塞项重新评审）。
- `brief` 永不超出 `max_bytes`。
- 8 个并发写进程、每个 100 次写入，零丢失。

### 14.3 属性测试
- 任意写入序列后，每个 `(scope, topic)` 至多一条 active。
- 版本链无环，与 `history` 一致。
- `brief` 与 `recall` 结果全部为 active。
- 幂等重试不增加记录数。
- 任意预算下输出不超字节数且为合法 UTF-8。
- 中文二元切分可还原顺序，子串可命中。
- 任意查询输入不会触发 FTS5 语法错误。
- `brief` 排序中，置顶记忆永远排在未置顶记忆之前。

### 14.4 Holdout 验收场景
1. 中文检索：写入含中文短语的 note，用其中间的两字子串查询能命中。
2. 中英混合：分别用其中的英文词和中文子串查询都能命中。
3. topic 演进：同一 topic 写三条不同 note，`brief` 只出现最后一条，`history <topic>` 显示三条。
4. 幂等重试：同一 note + topic 写三次，只有一条记录。
5. 并发写入：多进程对同一 topic 写不同 note，结束后只有一条 active，历史完整。
6. topic 漂移：已有 `deploy-branch`，再以 `deployment-branch` 写入相近内容，返回的 `similar_topics` 包含 `deploy-branch`。
7. 简报取舍：置顶一条早期核心规则，再写入 40 条近期零散笔记，`brief` 在 4096 字节内仍包含该核心规则。
8. 人类目标：`membox forget <topic>` 与 `membox history 2` 都能正确定位。
9. 软删：`forget` 后不再出现，重复 `forget` 成功，`history` 仍可见并标记 `forgotten`。
10. 超预算截断：大量长中文记忆，`brief` 设 `max_bytes: 512`，输出不超限、无乱码、带省略提示。
11. 零配置：删除数据库目录后运行 `membox`，自动建库，退出码 0。
12. connect：`--dry-run` 不改任何文件；正式运行前有备份；重复运行不重复写入；其他配置保持不变。
13. worktree：同一仓库两个 worktree 的 repo 记忆互相可见，`scope_label` 相同。
14. MCP 兼容：`2025-06-18` / `2025-11-25` 客户端连接后 `tools/list` 恰好返回 4 个工具；stdout 每行都是合法 JSON-RPC。

---

## 15. 路线图

自 v0.2 起，路线与验收合同以已批准的 [v0.2 技术规格](docs/specs/v0.2.md)（[GitHub Spec #20](https://github.com/gg-daddy/membox/issues/20)）和 ADR-0008 至 ADR-0013 为准，取代旧版把“JSONL 导出导入、更多客户端、预编译二进制”列在 v0.2、把开源发布列在 v0.3 的安排。公开开源、预编译产物、安装脚本、Homebrew Tap 与 AUR 分发已在 v0.1 发布线完成，见 [ADR-0007](docs/adr/0007-release-and-distribution.md)。

| 版本 | 目标与交付内容 | 规格与决策 |
| --- | --- | --- |
| v0.1 MVP（已发布） | 零配置本地库；`connect`；四个 MCP 动作（`brief` / `remember` / `recall` / `forget`）；topic 自动演进与漂移提示；有取舍且限字节预算的 `brief`；中文二元 FTS5 检索；`verify.Model` 不变量与 PBT；MIT 开源、三平台原生预编译产物、安装脚本、Homebrew Tap 与 AUR | ADR-0001 至 [ADR-0007](docs/adr/0007-release-and-distribution.md) |
| v0.2 跨机器基础与本机隔离 | 跨机器 `repo:<id>`（`.membox-id` -> 规范化 Git remote -> root commit -> 机器加盐本地路径）与安全的 v0.1->v0.2 迁移（备份 + 合成事件 + `scope_aliases`）；MCP 每次调用 `path` + 启动 `cwd` 解析（`roots/list` 暂缓，`router direct` 保留）；MCP 严格保持 4 个工具；`local` 物理隔离（独立 DB 与日志、`--local-only`、forget 先 shared 后 local 并报告 channel）；`kind` / `why` / `sources` 与本地 `usage`（brief 信号仍由 `recall_count` 驱动）；每机器按月 JSONL 事件日志、确定性 `replay` 与并发冲突保留（`brief` 和 `recall` 均标记冲突，`remember` / `forget` 全父指针解决）；CLI-only `export`（含 `--summary`，默认 `all`、不含 local、短标题 + Markdown bullets、确定性且限字节/行数）、只读 `doctor`、`migrate --from-magpie`（默认全局 topicless、`magpie:<id>` 幂等）和 Magpie-aware `connect`；纯本地、零网络、零 C FFI | [docs/specs/v0.2.md](docs/specs/v0.2.md)；[ADR-0008](docs/adr/0008-cross-machine-repository-scope-identity.md)、[ADR-0009](docs/adr/0009-per-call-mcp-project-resolution.md)、[ADR-0010](docs/adr/0010-physical-isolation-of-local-memories.md)、[ADR-0011](docs/adr/0011-event-logs-replay-and-conflict-preservation.md)、[ADR-0012](docs/adr/0012-memory-metadata-and-local-usage.md)、[ADR-0013](docs/adr/0013-cli-operations-and-magpie-connect.md) |
| v0.3 跨机器同步与 Magpie 切换 | 专用私有同步仓库；`membox sync` 通过系统 `git` 交换共享事件日志（可选外部 `age`）；后台异步同步；在 M4、M1、`omarchy-dev` 上完成机群灰度与验收；`local/` 永不进入同步；在验证 `export --summary` 质量与体积后，由 MagpieMaster 将 Magpie 共享说明中的记忆摘要切换为 `membox export --summary`，并关闭 Magpie 内置 `memory`（`magpie library instructions memory off` + `magpie library sync`） | 依赖 v0.2 共享事件日志、`replay` 与 `export --summary`；机群切换与 Magpie 配置变更由 MagpieMaster 执行 |
| v0.4 可选语义检索与维护 | 可选外部 `embedder_cmd` 与 sidecar 向量表（显式启用，FTS5 关键词检索保持默认与回退）；`membox gc`（在同步与 tombstone 语义稳定后单独定义保留与安全回收合同）；继续保持无 C FFI、无内置未审计 TLS/crypto | 具体向量模型来源、`embedder_cmd` 协议与 `gc` 保留策略在 v0.4 立项时另立规格与 ADR |

---

## 16. OpenCode 开工顺序
1. **能力验证**：建库、WAL、FTS5 + `bm25`、部分索引、中文分词，结论写入 README。
2. **核心模型**：`model.blood` 与三条铁律。
3. **存储与零配置**：路径、自动建库、scope 与 `scope_label`、并发、FTS、中文切分、相似度检查。
4. **CLI**：`membox`、`remember`、`recall`、`forget`、`history`、目标解析、`--json`。
5. **brief 排序**：置顶、信号分、预算截断。
6. **MCP**：4 个工具。
7. **connect**：检测、备份、写入、说明行。
8. **验收**：门禁、PBT、性能、holdout。

---

## 附录 A：手动接入 MCP（备用）

仅在无法运行 `membox connect` 时使用。以下为 OpenCode v2 规范格式（V2 写作 `mcp.servers`，旧的直接 `mcp.membox` 已弃用）；其他客户端格式不同，见 ADR-0005：

```json
{
  "mcp": {
    "servers": {
      "membox": {
        "type": "local",
        "command": ["membox", "mcp"],
        "environment": { "MEMBOX_AGENT": "opencode" }
      }
    }
  }
}
```
