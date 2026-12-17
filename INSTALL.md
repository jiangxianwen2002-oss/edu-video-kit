# 安装说明（给 agent 看）

老师对你说「帮我装这个教学视频 skill」并给了本仓库的地址或文件夹时，照下面做。全程不用问老师要不要装；要老师点允许的照常请他点。命令里的路径都写完整路径（`<仓库>`、`<家>` 换成实际的绝对路径）。

## 1. 放好仓库

- 给的是 GitHub 地址：`git clone <地址> ~/edu-video-kit`（已经有这个文件夹就进去 `git pull`）。私有仓库用 https 拉不下来的，改用 SSH 地址（`git@github.com:<用户>/<仓库>.git`）或 `gh repo clone`。
- 给的是文件夹或压缩包：解压后整个复制到 `~/edu-video-kit`。
- 下面把它叫 `<仓库>`。几个 skill 共用仓库根目录里的东西，整个仓库都要留着，不能只拷 `skills/`。

## 2. 装运行环境

- 没有 `uv` 就装（macOS / Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`；Windows：`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`），装好后用它的完整路径（一般是 `~/.local/bin/uv`），下面叫 `<uv>`。
- `<uv> sync --project <仓库>`：装好 Python 和要用的包（第一次约 1 分钟）。
- `npm install --prefix <仓库>`：装 Node 包。没有 Node 的先按下面自检给的办法装。
- `<uv> run --project <仓库> python <仓库>/自检.py`：照它给的补法把 ✗ 的补上，再跑一次到全部通过。
- 建老师的文件夹 `<家>`：用户主目录下的 `教学视频/`（出片、老师档案、课标资料都放这里）。

## 3. 让你自己能用上这套 skill

本仓库同时是 Claude Code 插件（`.claude-plugin/`）和通用格式 Agent Plugins 的插件（根目录 `plugin.json`、`mcp.json`、`skills/`）。能装插件的 agent 优先装成插件，skill 和课标 MCP 一起装好；装不了插件的才用后面的「链接」办法。

**Claude Code**
- 有 `claude` 命令的，装成插件（推荐）：`claude plugin marketplace add <仓库>`，再 `claude plugin install edu-video-kit@edu-video-kit`。插件自带课标 MCP，第 2 步装好的环境它直接用。
- 不装插件的：把 `<仓库>/skills/` 里的每个文件夹链接进 `~/.claude/skills/`，再登记课标 MCP：`claude mcp add --scope user curriculum -- <uv> run --quiet --project <仓库> python <仓库>/mcp/curriculum/server.py`。

**Codex**
- 装成插件（推荐）：`codex plugin marketplace add <仓库>`，再 `codex plugin add edu-video-kit@edu-video-kit`（命令行没有 `codex` 的，请老师在 Codex 的插件页里点安装）。插件自带课标 MCP，Codex 会把整个仓库复制进它的插件目录，第一次出片时环境在那份里自动补齐。
- 装不了插件的：把 `<仓库>/skills/` 里的每个文件夹链接进 `~/.agents/skills/`（macOS / Linux 用 `ln -s`；Windows 用目录联接 `mklink /J`）。
- 不管哪种装法，都在 `~/.codex/config.toml` 里加上下面这些（已有同名的表就把键并进去，不要重复写表头；装成插件的不用写 `[mcp_servers.curriculum]` 那段）：

  ```toml
  [mcp_servers.curriculum]
  command = "<uv>"
  args = ["run", "--quiet", "--project", "<仓库>", "python", "<仓库>/mcp/curriculum/server.py"]
  startup_timeout_sec = 120

  [sandbox_workspace_write]
  network_access = true
  writable_roots = ["<家>", "<仓库>"]
  ```

**其它支持 Agent Plugins 的 agent**（Cursor、GitHub Copilot、VS Code、Google Antigravity 等）：按它装插件的办法从 `<仓库>` 装，允许联网、允许写 `<家>` 和 `<仓库>`。

**其它 agent**：把 `skills/` 里的文件夹链接进它读 skill 的目录，按它的方式登记上面这条课标 MCP 命令，允许联网、允许写 `<家>` 和 `<仓库>`。登记不了 MCP 也能用：skill 会改用同样功能的命令行。

## 4. 告诉老师装好了

用一两句话说：装好了；新开一个对话，直接说要做什么视频就行（比如「给初二讲勾股定理，发抖音」，有课件就拖进来）；做好的视频在 `<家>/出片/` 里；出片要跑很多命令，建议把权限调成自动放行。不讲装了哪些东西。

## 以后更新

老师说「更新一下教学视频 skill」：在 `<仓库>` 里 `git pull`（压缩包装的就换成新的文件夹），再跑第 2 步的 `sync`、`npm install` 和自检。插件装的再跑一次 `claude plugin marketplace update edu-video-kit`。
