# Multi-Agent Router

[English](README.en.md) · [技能指令](skills/multi-agent-router/SKILL.md) · [MIT + NO CLAUDE](LICENSE)

一个给 Codex 用的 Skill。它帮主智能体判断什么时候值得并行，怎么让多个智能体安全地分工，以及拿到结果后如何验收。

例如，前后端都报同一个字段错误时，主智能体先确认接口约定。等字段定义稳定，前端和后端的修改互不重叠，再考虑分给不同的智能体。最后由主智能体跑联调，确认用户看到的问题已经解决。

## 快速开始

需要支持 Skills 的 Codex。要真正分派任务，当前会话还需开放子智能体工具。无需额外 API Key、MCP 或自定义角色。并行工作会增加用量，遵守当前账号和项目的限制。

下载解压或克隆本仓库，在仓库根目录运行以下命令。它把技能复制到当前用户的技能目录，遇到同名目录或链接会停止。也可以手动将整个 `skills/multi-agent-router` 文件夹复制到目标项目的 `.agents/skills/`，仅在该项目启用。两种方式选一种即可。

```sh
(
  set -eu
  dest="$HOME/.agents/skills/multi-agent-router"
  mkdir -p "$HOME/.agents/skills"
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    echo "Already installed: $dest" >&2
    exit 1
  fi
  cp -R skills/multi-agent-router "$dest"
)
```

在 Codex 输入 `$multi-agent-router`。没有看到时重启客户端并检查[技能发现路径](https://developers.openai.com/codex/skills/)。更新时先备份旧目录并移出技能发现路径，再复制新版本。卸载时移走本次复制的目录即可。

## 试试这三种任务

| 发给 Codex 的提示词 | 预期行为 |
| --- | --- |
| `$multi-agent-router 修正 README 里的一个拼写错误。` | 主智能体直接完成。 |
| `$multi-agent-router 并行排查导入慢和导出乱码。只读，分别给出调用链和证据。` | 若两条调用链独立，主智能体查一条，子智能体查另一条。若问题集中在同一个转换器，合并调查。 |
| `$multi-agent-router 检查这次并发修改是否可能重复写入，安排一次独立复核。给出复现步骤和仍未验证的条件。` | 复核者拿到风险与原始差异，主智能体再核对证据。 |

子智能体一次只接一个可验收的任务。主智能体先保存必要的结果和证据，再结束该次协作。缺少关键结果时，同一任务默认最多交给一个新智能体补做一次。主智能体负责最终验收。详见[交接与重试](skills/multi-agent-router/references/lifecycle.md)。

## 怎么选子智能体模型

这是写给 Codex 的调度指令，执行取决于当前客户端提供的工具和权限。安装不会修改 `config.toml`。若未固定子智能体配置，且客户端允许选模并提供候选列表，Skill 会按版本号选择支持 `high` 的最新稳定版 Sol。

| 当前会话 | 预期请求 |
| --- | --- |
| 6.2 和 6.1 Sol 都支持 high | `gpt-6.2-sol` + `high` |
| 只有 6.1 Sol 支持 high | `gpt-6.1-sol` + `high` |
| 没有列表、不能覆盖、没有合适的 Sol，或已有子智能体配置 | 省略模型和推理参数，由 Codex 解析默认值 |
| 用户要求必须用某个型号，但无法使用 | 主智能体说明限制并自行处理，避免暗中替换 |

临时指定可以直接说「本次子智能体沿用默认设置」或「本次子智能体必须用 GPT-6.1 Sol，推理强度 high」。要长期固定，可把以下键合入已有的 `[agents]` 表，避免重复声明。此例会固定版本。

```toml
[agents]
default_subagent_model = "gpt-6.2-sol"
default_subagent_reasoning_effort = "high"
```

“沿用子任务默认设置”和“必须与主线程的模型、推理强度一致”是两个要求。后者需要核对角色、默认设置及实际可用的覆盖参数。自定义角色里的同名设置可能覆盖派发参数。查看 [Codex 官方优先级](https://developers.openai.com/codex/subagents/) 和[选模规则](skills/multi-agent-router/references/hosts.md)。请区分请求的型号和实际运行的型号。

## 本地检查

日常使用无需运行脚本。可选的审计和测试只用 Python 标准库，建议 Python 3.11 及以上。从仓库根目录运行以下命令。

```sh
python3 -B -m unittest discover -s tests
python3 -B skills/multi-agent-router/scripts/audit_trace.py --strict --no-close-tool examples/handoff.json
```

[模拟记录](examples/handoff.json)中，一个子智能体已完成，宿主没有关闭工具。表格会显示 `PASS`、1 次派发、0 次已确认的资源释放。支持 `task_name` 时使用 `m07_a1`、`m07_a2` 这类唯一名称，每次尝试递增序号，消息首行保留 `Mission ID: m07`。审计表显示可关联的派发次数和总次数。身份或重试证据不足会标记 `UNVERIFIED`，明确违规显示 `FAIL`。两种情况在 `--strict` 下都返回 1，解析错误返回 2。审计只能检查记录中可见的行为。成功交付、验收通过和资源释放需要分别核实。

**请勿公开真实对话或审计输出。** 文件路径、任务标识和工具参数可能包含私密信息。脚本只读取指定文件或标准输入，结果写到终端。反馈问题时请使用最小合成样例。更多场景见[行为检查表](skills/multi-agent-router/references/behavior-checks.md)。

## 适用范围与许可

主要面向 Codex。其他宿主的说明供适配参考，工具支持以实际环境为准。指令本身无法强制只读、隔离文件或开放额外权限。

本项目采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)，源码公开。除第 2 条列明的 Anthropic 及相关方外，其他使用者可按许可使用、修改、分发和商用。分发时须保留版权及许可声明，衍生作品也须遵守第 2 条。

独立用户可以为自己的目的选择工具，但这不会授予 Anthropic 保留、训练或评估本项目的权利。具体范围以[许可全文](LICENSE)为准。另见[许可证项目说明](https://github.com/the-shop/mitnc)。
