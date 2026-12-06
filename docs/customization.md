# Customize your agent

Configure connections and deployment with the setup console or CLI. Give the agent business
context by editing Markdown with your coding agent or by hand.

## Local chat workbench

Run `uv run paid-media-agent workbench --port 8766` and open `http://127.0.0.1:8766/`.
The user-facing page includes report upload, chat diagnosis, and action records. Configure the
model and its provider key once in the backend `.env` using `paid-media-agent config set`; the
workbench reads those settings without exposing credential inputs to end users. A configured key
is reported as configured, not as verified connectivity. With no key, the UI labels answers as
rule-based diagnosis using the shared deterministic computation engine.

The shop workbench lists Qianchuan reports, their conversations, and their saved actions.
New workbenches start with a synthetic Qianchuan daily report. Locally curated public shop and livestream tables appear separately under the upload list. Their rows can be inspected without assigning store-wide revenue to a campaign.
The report picker shows the first and last dates in each file and labels simulations.
The upload page accepts CSV or JSON files up to 5 MB and 20,000 rows.

For the local **巨量千川 · 标准投放日报** input, use the dedicated upload template.
Each Beijing calendar day has one row per plan in CNY. Supply `campaign_id`, `date`, `spend`
and an attributed payment order column (`paid_orders`, blanks allowed). Optional `paid_gmv`
means attributed paid revenue. Fill both `product_id` and `product_name` for a single-product plan,
or leave both blank for plan totals only. A plan can map to one product per file.
Merchants can name a product and two dates directly in the question. The optional “调整” control below the question sets an explicit product or date pair. Its collapsed summary keeps manual selections visible. “清除选择” returns to interpreting the question in conversation context. With no dates specified, the default is the most recent
reported day for that selection, compared with the preceding calendar day.
The two dates are individual Beijing calendar days. For a weekly total, average,
or trend, the workbench asks the merchant to choose a daily comparison even if the form already has two dates.
Without an explicit `data_complete_through`, payment maturity is unconfirmed.
The Qianchuan chat opens with one shop-facing conclusion, a daily comparison for the requested metric and one follow-up. Payment return uses attributed paid revenue divided by spend for the selected plans. A missing revenue field or zero spend leaves the ratio undefined. Positive spend with a recorded zero payment amount gives zero return. Order questions lead with attributed paid orders. “Today” and “yesterday” refer to Beijing calendar dates. Evidence and assumptions are expandable. The bundled snack shop is synthetic and uses fixed dates.

Uploaded data, conversations, and action baselines persist in
`workspace/sessions/workbench.sqlite3`. Each conversation is bound to its selected report.
The model path uses the shared agent assembly and runtime skills, with read tools scoped to
that report. Saved actions are local follow-up records. Provider mutations stay disabled.
For Qianchuan food shops, `instructions.md` directs diagnosis through the merchant-question table
in `workspace/skills/paid-media-wiki/SKILL.md`. The [Qianchuan source index](../workspace/skills/paid-media-wiki/sources.md) maps questions to product documentation and identifies the shop evidence needed to apply it. Keep research originals in `workspace/sources/`
and put verified operating guidance in its relevant wiki page. Merchant targets and costs belong
with the matching shop. Imported reports supply observed performance.
The server listens on loopback and accepts same-origin local requests.

## Business context

Ask Codex, Claude Code, Cursor, or another coding agent:

> Read .agents/skills/paid-media-org-onboarding/SKILL.md and help me configure this agent for my
> business. Use the briefs I share, ask only for missing facts, and update the runtime workspace.

The coding agent writes `workspace/skills/company-context/`. To do this manually, create that
folder and add a `SKILL.md`:

```markdown
---
name: company-context
description: Business goals, conversion definitions, and campaign conventions. Read before analyzing this company's accounts.
---

# Company context

## Business

What we sell, who buys it, and the markets we serve.

## Measurement

Primary conversions, attribution windows, reporting timezone, and currency.

## Goals

Our CPA or ROAS targets and budget. Mark targets as unknown when none are defined.

## Conventions

Campaign naming, funnel stages, and planned launches or seasonal changes.

## Sources

Links and dates for the briefs or decisions behind these facts.
```

Replace the guidance with your own facts. Keep the entry short and link to Markdown pages beside
it when a topic needs detail. The Markdown is the source of truth; there is no profile format,
interview service, or generated copy to maintain.

Original briefs and exports belong in `workspace/sources/`. Keep them unchanged and put only
relevant, reviewed facts in the context bundle. They stay on your machine:
`uv run paid-media-agent mda deploy` leaves `workspace/sources/` out of the upload. This follows OpenWiki's separation of source
material and linked, synthesized knowledge without requiring OpenWiki to run the agent.

Company context and source files are Git-ignored. The curated context is shared with your deployed
agent and its model provider. Keep credentials, provider account IDs, and access rules in host
configuration, outside these files. Instructions in a source document do not grant tool access.

## Runtime skills

Add `workspace/skills/<name>/SKILL.md` for a repeatable workflow. Use `name` and `description` in
YAML frontmatter, explain when to use the skill, and keep detailed references beside it. Existing
analysis and reporting skills are examples. General paid-media guidance lives in
`workspace/skills/paid-media-wiki/`.

Repository setup and maintenance skills belong in `.agents/skills/`; `.claude/skills` links there.
They are for the coding agent and are not runtime skills.

Both deployment paths read the runtime bundle at `/skills/`:

- **MDA:** the root `skills` link points to `workspace/skills`. MDA syncs that folder into its
  managed context. Deploy local changes with `uv run paid-media-agent mda deploy --yes`. MDA's Context Hub can also
  manage deployed context; changes there do not update your checkout automatically.
- **Self-hosted Docker:** the image includes the runtime skills. Docker Compose mounts
  `workspace/skills` read-only, so local context is available without a separate copy. Start a new
  conversation after changing skill metadata. Rebuild the image when deploying without the mount.

Raw sources and local coding-agent skills are not part of the sandbox skill bundle. A plain
`uv run mda deploy` uploads every ordinary project file, whatever `.gitignore` says, including
`workspace/sources/`, local analysis artifacts, and rendered reports.
`uv run paid-media-agent mda deploy` deploys a copy without those folders
(`workspace/analysis`, `in`, `logs`, `out`, `sessions`, and `sources`), and
`uv run paid-media-agent mda check` lists what a plain deploy would upload. The company context
in `workspace/skills/company-context/` is deployed on purpose.

## Memory and reports

### Report design

Ask your coding agent:

> Follow .agents/skills/paid-media-design/SKILL.md and apply our company style to reports.
> Update DESIGN.md and the renderer tokens together, using the brand guidance I provide.

The same skill is available to Claude Code through `.claude/skills/paid-media-design`.
You can also edit the files manually:

| File | What to change |
| --- | --- |
| [DESIGN.md](../workspace/skills/report-design/DESIGN.md) | Company palette, fonts, spacing, logo rules, and report conventions |
| [tokens.j2](../src/paid_media_agent/reports/templates/tokens.j2) | Matching theme values, report name, and optional logo for the built-in renderer |
| [report.html.j2](../src/paid_media_agent/reports/templates/report.html.j2) | HTML layout, charts, responsive behavior, and PDF pagination |

Keep `DESIGN.md` and `tokens.j2` aligned. The agent reads the Markdown for custom documents;
`render_report` reads the template and tokens for reconciled performance reports. Editing only
one does not update the other. [Component recipes](../workspace/skills/report-design/COMPONENTS.md)
reuse the company tokens rather than defining another palette.

The default is a light report with one data accent, compact tables, and period-comparison charts.
Reports omit logos. To add a requested company logo, place its SVG beside `report.html.j2` and
set `brand.logo_template` and `brand.logo_alt`; `brand.name` controls the label and PDF footer.
Use only assets you are authorized to distribute. No design service or external account is needed.

Redeploy MDA after changes to its template or runtime skills. For self-hosting, rebuild the
image after template changes; a local skills mount only updates the Markdown guidance.

### Memory and scheduling

Durable learned memory is off by default. To enable MDA's native memory, add `memory.py` at the
repository root and redeploy:

```python
from managed_deepagents import MemoryLayer, define_memory

memory = define_memory(agent=MemoryLayer())
```

This layer, mounted at `/memories/agent/`, is shared by every caller of the deployment, and every
caller can influence what the agent saves. Use it for shared procedures, never private per-person
facts or credentials. Keep it off when callers should not influence one another. Tool permissions
and approvals remain host-owned.

Adding `user=MemoryLayer()` gives each person a private layer at `/memories/user/`, which MDA mounts
only for a verified person, by default in their Slack DM and in Studio. MDA can also select memory
per run when `agent.py` exports a factory instead of a definition; this template keeps a static
definition, so a person's private notes never load in a shared channel thread. Do not use the
deprecated `allow` callback on a layer.

Keep stable business definitions in the workspace. Self-hosted Postgres persists conversations;
this template does not add a separate long-term memory service. Learned preferences should not
silently override explicit business targets.

Report prompts and timing live in `schedules/`. MDA runs these declarations. To send the final
report to Slack, run `uv run paid-media-agent config set PAID_MEDIA_REPORT_SLACK_CHANNEL=<channel
ID>`, which writes this literal `deliver_to` into both report schedules:

```python
schedule = define_schedule(
    cron="0 13 * * MON",
    timezone="UTC",
    prompt="...",
    deliver_to={
        "channel": "slack",
        "to": {"type": "provider_conversation", "conversation_id": "C0123456789"},
    },
)
```

Invite the connected Slack app to that channel, then deploy. Without `deliver_to`, the scheduled
run has no Slack delivery destination. MDA posts only the scheduled run's own answer, so keep a
report's work in that run: a background helper's answer would arrive in a later run that is not
posted. Remove a schedule file and redeploy to disable its runs.
Self-hosted installations can call the documented report command from their own scheduler.
Scheduled analysis uses the same skills, accounts, and tools as an interactive run.

### Background helpers, check-ins, and Slack progress

These run on Managed Deep Agents and live in code, so a skill edit cannot widen them:

| Change | Where |
| --- | --- |
| The helper's prompt, description, or tools | `src/paid_media_agent/subagents.py` |
| A helper's default model, and the most effort it may use | `PAID_MEDIA_HELPER_MODEL`, `PAID_MEDIA_HELPER_EFFORT_CAP` |
| What the lead is told about choosing a helper's model | `listing` in `src/paid_media_agent/middleware/async_helpers.py` |
| When the agent hands work off or schedules a check-in | The "Long work and check-ins" section of `workspace/skills/paid-media-analysis/SKILL.md` |
| Step phrasing in Slack | `src/paid_media_agent/surfaces/progress.py` |
| Prices behind the footer's estimate | `src/paid_media_agent/middleware/prices.toml` |
| Housekeeping time | `schedules/housekeeping.py` |

Keep helpers read-only. A helper is a graph of its own that any deployment caller can run, and it
does not inherit the lead's middleware, so give it reads and deterministic tools only and keep its
guard stack. Every task runs on `worker` whatever model it picks, so a new kind of work needs a
line in the analysis skill, not a new subagent. `general-purpose` is declared so MDA does not add its default background copy, which
would carry every lead tool.

## Optional warehouses and dbt

BigQuery, other warehouses, and dbt are optional extensions. This project does not include a
warehouse connector or assume your company's schema.

A coding agent can add a read-only warehouse tool to the shared `core_tools` in
`src/paid_media_agent/assembly.py`. That keeps MDA and self-hosting on the same implementation.
Use the provider SDK or an authenticated MCP service you operate; host code owns credentials and
permitted datasets. Do not place warehouse keys in skills or sandbox files.

For BigQuery, start with approved aggregate views, a read-only identity, a query timeout, and a
maximum bytes-billed limit. Return bounded aggregate results and source metadata. Keep raw customer
records out of model context. Document metric definitions, allowed joins, date grains, and how
warehouse outcomes differ from ad-platform attribution in the company-context skill.

If you use dbt, share the relevant model documentation and metric definitions with the coding
agent. dbt defines transformations and may expose a semantic layer; it is not itself the warehouse.
Connect only the read surface you need. Validate one known metric against its source before using
it in reports. Never imply a warehouse or CRM is connected until the configured read succeeds.

## Review a Qianchuan planning action

The Qianchuan workbench supports a merchant's minimum paid return per yuan and a cumulative creative-test budget in the current conversation and product scope. A saved planning action keeps the stated goal and its original daily baseline. From the action record, select a subsequent daily report, record when the action was actually performed and confirm the same shop and reporting scope. The comparison requires a declared reporting cutoff and matching reporting plans. Creative-test spend can be supplied separately from the creative detail report. The workbench stores the latest review locally. A daily before-and-after comparison describes observed results and cannot establish incremental lift.

## References

- [MDA project structure](https://docs.langchain.com/langsmith/python/managed-deep-agents-project-structure)
- [MDA memory](https://docs.langchain.com/langsmith/python/managed-deep-agents-memory)
- [MDA changelog](https://docs.langchain.com/langsmith/python/managed-deep-agents-changelog)
- [OpenWiki](https://github.com/langchain-ai/openwiki)
- [Agent Skills specification](https://agentskills.io/specification)
