# membox

[English](README.md) | 简体中文

给所有编程 Agent 共用一个本地大脑——零配置、不臃肿、不留过期垃圾。

`membox` 是一个用 Blood 编写的单二进制本地共享记忆 CLI 和 stdio MCP server。OpenCode、Pi、Claude Code、Codex 和 Cursor 可以直接读写同一份本地记忆。

当前版本：v0.1（MIT 许可证）。参见 [CHANGELOG.md](CHANGELOG.md)、[PRD.md](PRD.md) 和 [docs/adr/](docs/adr/)。

## 安装

预编译二进制覆盖三个平台：macOS Apple Silicon（`macos-arm64`）、Linux `x86_64`（`glibc 2.35+`、`generic` CPU 基线）和 Linux `arm64`（`glibc 2.35+`）。

### 1. macOS（Homebrew）

```sh
brew install gg-daddy/tap/membox
```

### 2. Omarchy / Arch Linux（AUR）

```sh
yay -S membox-bin
# 或
paru -S membox-bin
```

### 3. macOS 与 Linux 安装脚本

```sh
curl -fsSL https://raw.githubusercontent.com/gg-daddy/membox/main/scripts/install.sh | sh
```

脚本会自动识别系统与架构，用 `SHA256SUMS.txt` 校验归档，再以原子方式安装到 `~/.local/bin/membox`，无需 root 权限。

### 4. 从源码构建

需要 Blood v0.0.27（详见下文 [构建](#构建)）：

```sh
just install
# 或
blood build -o ~/.local/bin/membox
```

> 说明：Blood v0.0.27 没有提供 `macos-x86_64` 工具链，因此不发布 Intel macOS 预编译包，详情见 [ADR-0007](docs/adr/0007-release-and-distribution.md)。Apple Developer ID 公证推迟到 v0.1 之后（通过 `brew` 或 `curl | sh` 安装不会写入浏览器隔离标记；如通过浏览器手动下载，可执行 `xattr -d com.apple.quarantine <path>` 解除）。

## 前 60 秒上手

```sh
membox connect
```

`membox connect` 会自动检测本机已安装的编程 Agent，备份原有配置文件，注册 `membox mcp`，并询问是否添加一行提示，让每个 Agent 在会话开始时调用 `brief`。可先用 `--dry-run` 预览，或用 `--yes` 跳过交互确认。

没有 `init` 命令。数据库会在首次使用时自动创建在 `~/.local/share/membox/membox.db`（也可通过 `$MEMBOX_DB` 指定）。

### 搭配 Magpie 使用

如果你通过 Magpie Library（开启 MCP Router）统一管理 MCP server，请先安装二进制，再把 `membox` 设为 `direct` 模式，这样每个 Agent 都会在自己的项目目录启动 `membox mcp`，避免落到 Magpie 共享目录里：

```sh
just install
magpie library mcp add membox ~/.local/bin/membox mcp agents=agy,antigravity,claude,codex,opencode,pi,dsh,kimi,hermes
magpie library mcp router membox direct
```

然后在 Magpie Library 的共享指令里加上：`At session start, call the membox "brief" tool and follow what it says.`（`membox connect` 会自动跳过包含 `<!-- magpie:begin` 的指令文件，避免被同步覆盖）。

## 开场简报

```sh
membox
```

```text
membox   repo: membox   +  global

 #  topic              note                                              source        age
 1  * release-process  Tag releases only from main after CI is green.     opencode      12d
 2    deploy-branch    Deploy from the release branch only.               claude-code   2d
 3    test-db          Local tests need Postgres on port 5433.            codex         5h

 global
 4  * commit-style     Write commit messages in English.                  codex         9d

* = pinned    4 active memories
Topics in use: release-process, deploy-branch, test-db, commit-style
```

置顶规则排最前，其次是按使用热度排序的主题规则，最后是最近的无主题随手记。

## 日常命令

```sh
membox remember "Deploy from the release branch only." --topic deploy-branch
membox remember "Tag releases only from main after CI is green." --topic release-process --pin
membox recall "release"
membox forget test-db
membox history deploy-branch
membox history 2
membox mcp
```

- 每条记忆由 `note` 和可选的 `topic` 组成。
- 往同一个 `topic` 写入新内容会替代旧记忆，并保留完整演进历史。
- 写入无主题记忆或新主题时，会提示相似的已有主题，方便所有 Agent 复用统一命名。
- `forget` 和 `history` 支持传入主题名、列表序号或内部 id。
- 所有命令都支持 `--json`。

## MCP 工具

| 工具 | 用途 |
| --- | --- |
| `brief` | 返回按字节预算裁剪后的开场简报，涵盖当前仓库和全局关键记忆 |
| `remember` | 新增记忆或演进同一主题的活跃记忆，并返回相似主题提示 |
| `recall` | 有上限的关键词检索，支持中英文 |
| `forget` | 按主题、列表序号或内部 id 软删除记忆 |

## 构建

```sh
just check && just test-fast   # 快速内循环（跳过 4-memory 模型穷举证明）
just verify                    # 完整门禁：release 测试 + 单次构建 E2E + 10k 基准
just install                   # 构建并安装到 ~/.local/bin/membox
```

对应的原生命令为 `blood check && blood lint && blood test` 与 `blood build`。

依赖 Blood v0.0.27。

## 验收与 10k 性能基线（v0.1）

一键复现静态检查、lint、形式化模型证明、属性测试、多进程并发压测、二进制 E2E 验证与 10,000 条记忆基准测试：

```sh
just verify
# 或单独运行：
just e2e
just bench
```

### 10,000 条记忆延迟基线（`omarchy-dev`，release 二进制 `d6c4591`/`59019d1`，3 次预热后 `N = 25`）

`scripts/bench_10k.py` 生成的测试库包含 10,000 行 `memories`（7,000 行 `active` = 3,000 条双版本主题链 + 4,000 条无主题随手记，分布于当前仓库与 `global`，外加 3,000 行 `superseded`；7,000 行含 CJK bigram 的 `memories_fts`；4.17 MiB WAL 数据库）。

| 门禁 / 场景 | p50 | p95 | max | PRD §14.2 目标 | 结果 |
| --- | ---: | ---: | ---: | --- | --- |
| 裸 `membox`（开场简报，E2E 进程） | 34.58 ms | 37.80 ms | 37.91 ms | p95 < 50 ms | PASS |
| `membox recall`（英文单词 + `recall_count` 写入） | 6.70 ms | 8.29 ms | 8.71 ms | p95 < 50 ms | PASS |
| `membox recall`（英文双词 OR 合并 + `recall_count` 写入） | 7.36 ms | 8.76 ms | 9.65 ms | p95 < 50 ms | PASS |
| `membox recall`（CJK 3-bigram + `recall_count` 写入） | 6.34 ms | 7.61 ms | 7.80 ms | p95 < 50 ms | PASS |
| `membox mcp` 启动到 `initialize` 响应 | 2.10 ms | 2.45 ms | 2.66 ms | p95 < 100 ms | PASS |
| `membox mcp` 启动 + 首次 `brief` 响应（10k 库） | 40.01 ms | 47.30 ms | 48.27 ms | p95 < 100 ms | PASS |
| `remember` 相似主题检测额外耗时（MCP 会话内） | 0.56 ms | 3.17 ms | 6.44 ms | extra < 10 ms | PASS |
| `remember` 相似主题检测额外耗时（CLI E2E 差值） | 0.51 ms | 3.20 ms | 3.39 ms | extra < 10 ms | PASS |

### 并发压测、形式化验证与测试汇总

- **并发首次初始化（`scripts/verify_e2e.py`）**：5 轮 x 8 并发进程（`40/40` 退出码 `0`；扩展压测 40 轮 x 8 进程 `320/320` 退出码 `0`），验证目录权限 `0700`、数据库权限 `0600`、`PRAGMA journal_mode=wal`、`meta.schema_version='1'`、`PRAGMA integrity_check=ok`。
- **8 写进程 x 100 次 `remember` 压测（`PRD §14.2`）**：`800/800` 并发写入全部成功（无丢失写入，耗时约 2.79 s），`memories` 800 行、`active` 与 `memories_fts` 均为 211 行，11 条历史链全部线性无环，`integrity_check=ok`。
- **WAL 写锁竞争（`scripts/verify_e2e.py`）**：约 400 ms 外部 `BEGIN IMMEDIATE` 锁通过 `busy_timeout` + 重试平稳消化；持续超时的锁在退避重试后退出码 `4`（`database busy, retry`），无半写入。
- **二进制 E2E 契约（`scripts/verify_e2e.py`）**：覆盖版本一致性（`--version` 与 MCP `serverInfo`）、CJK 中间子串与双语检索、主题演进与幂等重试、相似主题提示、置顶优先级与 512 字节 CJK 安全截断、目标解析、零配置自动建库、隔离 `membox connect`、`git worktree` 共享作用域，以及 MCP stdio 多版本握手、EOF 与断管退出。
- **Blood 测试套件（`110/110` 通过）**：包含 16 个 `verify.Model` 与纯生命周期测试（含 4-memory 穷举证明 `4,258,449` 状态 / `89,169,494` 边、3 个不变量突变检出和 1 个防空转对照）、10 个 `std.Tape` 属性测试（716 次确定性试验）、8 个集成验收测试及 76 个边界接缝测试。

## Blood 0.0.27 验证记录

Phase-0 能力验证（`omarchy-dev`、Linux x86_64、Blood 0.0.27 `#b574eb11`、`sqlite3` 3.55.0）确认了纯 Blood 无 C FFI 路线：使用 `Fs.create_dir_mode` / `Fs.open_mode_os` 保证 `0700`/`0600` 权限，以每词独立 FTS5 `MATCH` 规避 `bsqlite` 不支持 `OR` 的限制，并通过 `open_rw_trusted` 控制 10k 热路径延迟。完整技术记录见英文版 [README.md#verified-on-blood-0027](README.md#verified-on-blood-0027)。

## 文档与设计背景

- [PRD.md](PRD.md) —— 产品定义与验收门禁（设计背景）。
- [GLOSSARY.md](GLOSSARY.md) —— 统一领域术语表。
- [docs/adr/](docs/adr/) —— 架构决策记录（`0001` 至 `0007`，涵盖检索、存储、分发策略等）。
- [CHANGELOG.md](CHANGELOG.md) —— 版本变更日志。

## 许可证

采用 [MIT 许可证](LICENSE)（`Copyright (c) 2026 Scott Chen`）。
