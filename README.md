# 千川投放助手

给自己打理巨量千川投放的小店店主。上传标准投放日报后，可以用自己的话问「一单贵了多少」「钱为什么花不出去」「组合装还值得投吗」。工作台展示两个自然日的花费和支付订单，支持保存行动并复查。

## 在本机运行

需要 Python 3.12 或以上版本及 uv。在仓库根目录运行：

```sh
uv sync --frozen
uv run paid-media-agent workbench --port 8768
```

打开 <http://127.0.0.1:8768/>，选择内置的模拟零食日报。首次可问「组合装周六比周五每单多花了多少钱？」。未配置模型时，页面提供规则诊断。模型配置见[中文导读](README.zh-CN.md)。

体验模拟店铺的保本分析时，可将 [演示成本卡](examples/snack-demo-costs.md) 复制到本地：

```sh
mkdir -p workspace/skills/company-context
cp -n examples/snack-demo-costs.md workspace/skills/company-context/SKILL.md
```

真实店铺请使用自己的成本资料。密钥、上传报表和对话库保存在本机。查看[千川诊断知识库](workspace/skills/paid-media-wiki/SKILL.md)。

本项目基于 [LangChain Paid Media Agent](https://github.com/langchain-ai/paid-media-agent)，沿用 [Apache-2.0 许可证](LICENSE)。下面保留上游框架的可选部署说明。

<details>
<summary>上游部署和开发文档</summary>

## Deploy to your team's Slack

This repository is a [Managed Deep Agents](https://docs.langchain.com/langsmith/python/managed-deep-agents-overview?utm_source=github&utm_medium=readme&utm_campaign=paid-media-agent)
project, so it deploys as it is. You need a LangSmith account, a model key, and a
[Pipeboard](https://pipeboard.co/pricing) token for your ad accounts (it has a free plan). In your
own terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/langchain-ai/paid-media-agent/main/install.sh | bash
cd paid-media-agent
uv run paid-media-agent config set LANGSMITH_API_KEY ANTHROPIC_API_KEY PIPEBOARD_API_TOKEN
uv run paid-media-agent accounts discover --add
uv run paid-media-agent mda deploy --yes
```

- The installer gets [uv](https://docs.astral.sh/uv/) if you need it, clones the repository, and
  installs its dependencies.
- `config set` asks for each key without showing it. Use a LangSmith personal access token
  (`lsv2_pt_...`).
- `accounts discover --add` maps every ad account your Pipeboard token reaches to an alias.
- `mda deploy --yes` checks the project, then deploys it, sandbox and Slack app included.

The first deploy asks which Slack app to use and prints a link to install it in your workspace; a
workspace admin may have to approve it. Then message the app under **Apps** in Slack, or `/invite`
it to a channel and mention it. The
[deploy guide](docs/deploy-mda.md) covers each step, what ships, the LangSmith Gateway, and test
copies.

**Or ask your coding agent.** Paste this into Claude Code, Codex or Cursor, from any folder:

```text
Deploy LangChain's open-source paid media agent to my Slack workspace with Managed Deep Agents.

1. Install it with `curl -fsSL https://raw.githubusercontent.com/langchain-ai/paid-media-agent/main/install.sh | bash`, then work in the `paid-media-agent` folder it creates.
2. Read `AGENTS.md` and follow the `paid-media-onboarding` skill. Ask me its setup questions in one message.
3. Tell me which keys you need. I'll type them myself with `uv run paid-media-agent config set <KEY>` in my terminal; never ask me to paste a key in chat.
4. Run `uv run paid-media-agent demo --with-proposal`, then `uv run paid-media-agent mda check`, and fix what it flags. Read me its warnings.
5. Have me run the first deploy, `uv run paid-media-agent mda deploy --yes`, in my own terminal: it bills, builds the agent's sandbox and sets up the Slack app. Ask me before later deploys.
6. When it's live, walk me through messaging the agent in Slack and asking a first question about last week's spend.
```

Once the repo is open, say what you want. [AGENTS.md](AGENTS.md) routes each request to a
step-by-step [skill](.agents/skills/). It never asks you to paste a key into the chat.

| Say | It will |
| --- | --- |
| "Deploy it to our Slack." | check the install, tell you which keys to enter, connect your accounts, and hand you the deploy command after your yes |
| "Add our business context." | draft your goals, conversions, and campaign conventions from your briefs, and ask only what's missing |
| "Make the reports match our brand." | update the report design and renderer together |
| "Connect our X Ads account." | add the direct adapter's keys and map the account |

## What it does

- **Compares campaign performance** across connected accounts: spend, conversions, cost per lead,
  return on ad spend, and budget pacing, in each account's currency.
- **Investigates changes.** It finds the campaigns behind a shift, checks the supporting data, and
  flags gaps that could change the conclusion. Missing data is never treated as zero.
- **Sends reports.** Weekly and monthly reports run on a schedule and post their summary to the
  Slack channel you choose. The full report, with charts, campaign tables, and recommendations,
  renders as HTML.
- **Prepares changes for review.** It drafts a budget or status change with the reason, the risk,
  and how to measure and reverse it, and waits for an authorized person to approve.
- **Works in the background.** Long multi-account pulls and full reports go to read-only helpers
  on the model it picks for each task, and it answers in the same thread when they finish.
- **Comes back later.** Ask it to check how an approved change did in two days, and it schedules
  its own check-in.

## How it works

Paid Media Agent is a [Deep Agents](https://github.com/langchain-ai/deepagents) agent deployed on
Managed Deep Agents, which runs the Slack app, a sandbox per thread, schedules, background helpers,
and tracing. The model decides what to investigate; code computes every metric and checks every
report figure against the source data.

- **Slack.** Each step shows above the reply while it works ("Reading Google Ads campaign
  performance"), and the reply ends with helpers running, minutes taken, and an estimated cost.
- **Ad platforms.** [Pipeboard](https://pipeboard.co/integrations) connects Google Ads, Meta Ads,
  LinkedIn Ads, TikTok Ads, Pinterest Ads, Snap Ads, Reddit Ads, and Google Analytics; X Ads and
  OpenAI Ads use read-only direct adapters. Host code holds the credentials and account ids; the
  model sees aliases.
- **Skills and a wiki.** Analysis, reporting, and change workflows are [skills](workspace/skills/),
  and a [paid-media wiki](workspace/skills/paid-media-wiki/) covers attribution, platform
  differences, benchmarks, and budget decisions. Your business context sits beside them.
- **Background helpers and check-ins.** Helpers are async subagents with read-only tools, each on
  the model the agent picks for its task. They send the agent progress notes, and an urgent one
  wakes it. Check-ins are one-time schedules on the thread.
- **Writes.** Mutations run only through a typed proposal, a persisted approval of that exact
  proposal, one attempt, and a readback.

Read the [architecture](docs/architecture/README.md), or start changing it:
[instructions.md](instructions.md) · [workspace/skills/](workspace/skills/) ·
[Customization](docs/customization.md) · [Operations](OPERATIONS.md).

## Try it locally

For the local Chinese chat workbench, run `uv run paid-media-agent workbench` and open
`http://127.0.0.1:8766/`. It includes CSV/JSON report uploads, campaign diagnosis, conversation
history, and saved actions. Model credentials are read from the backend environment. Without a
configured model key, the interface explicitly uses local rule-based diagnosis and shared metric
calculations. See [Customization](docs/customization.md#local-chat-workbench).

The demo runs a scripted analysis and a simulated budget change against synthetic accounts. It
needs no keys, calls no model, and touches no live campaign:

```bash
uv run paid-media-agent demo --with-proposal
```

With a model key in `.env`, ask a real question or render a report:

```bash
uv run paid-media-agent ask "Which campaigns had the largest increase in cost per lead last week?"
uv run paid-media-agent report --cadence weekly
```

`uv run paid-media-agent setup` opens a local console for the same setup: model, accounts, and
deployment, in your browser.

## Make it yours

| Want | Add | Guide |
| --- | --- | --- |
| Your goals, conversions, and naming | `workspace/skills/company-context/` | [`paid-media-org-onboarding` skill](.agents/skills/paid-media-org-onboarding/SKILL.md) |
| Your report style | `DESIGN.md` and the renderer tokens | [Report design](docs/customization.md#report-design) |
| Where and when reports post | `PAID_MEDIA_REPORT_SLACK_CHANNEL`, `PAID_MEDIA_REPORT_TIME`, `PAID_MEDIA_REPORT_TIMEZONE`, and the report days | [Operations](OPERATIONS.md#reports-and-schedules) |
| Another model | `PAID_MEDIA_MODEL` and its key, or the LangSmith Gateway | [Models](OPERATIONS.md#models) |
| Warehouse or CRM data | a read-only tool in the shared assembly | [Optional data sources](docs/customization.md#optional-warehouses-and-dbt) |
| Live changes | a write policy and the release gates | [Live-write runbook](docs/operations/live-write-runbook.md) |

Settings live in `.env`, account aliases in `config/accounts.toml`, and company context in
`workspace/skills/company-context/`. All three are Git-ignored. Redeploy with
`uv run paid-media-agent mda deploy --yes` after a change.

## Questions

**What does it cost?** The code is free (Apache 2.0). You pay your model provider and Pipeboard
(free for 2 ad accounts). Managed Deep Agents
[hosting is paid](https://www.langchain.com/pricing?utm_source=github&utm_medium=readme&utm_campaign=paid-media-agent).
A Slack reply that did work ends with its estimated model cost.

**Can it change my campaigns by itself?** No. Live changes are off until an operator enables them,
every change needs an authorized person's approval of the exact proposal, and the kill switch
(`paid-media-agent writes kill-switch on`) stops them all.

**Which models?** Claude Opus 5.5 by default. OpenAI, Google, any OpenAI-compatible endpoint, and
the LangSmith Gateway work too; `PAID_MEDIA_MODEL_EFFORT` sets reasoning effort. Background helpers
can run on a different model per task, with its key in `.env`; `PAID_MEDIA_HELPER_MODEL` sets their
default.

**Do I need Slack?** No. Use LangSmith Studio (`uv run mda dev`), the deployment's API, or the
terminal (`paid-media-agent ask`). Background helpers and check-ins need Managed Deep Agents.

**PDF reports?** On Managed Deep Agents reports are HTML: the managed build installs core
dependencies only. The self-hosted Docker image includes WeasyPrint, so reports there are HTML and
PDF.

**Can I run it on my own servers?** Yes. [Self-hosting](docs/self-hosting.md) runs the same agent
with Docker, Postgres, an HTTP API, and your own Slack app:

```bash
uv run paid-media-agent config generate PAID_MEDIA_API_TOKENS PAID_MEDIA_APPROVAL_SIGNING_KEY
docker compose up -d --build
```

---

[Apache 2.0](LICENSE) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md)

</details>
