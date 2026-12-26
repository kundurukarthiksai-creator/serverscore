# ServerScore

**A living public scoreboard for MCP servers: weekly automated [MCPProbe](https://github.com/kundurukarthiksai-creator/mcpprobe) scans, graded report cards, and ranking history.**

There are hundreds of published MCP servers and no public, independent record of how they behave: whether they follow the protocol, whether their tool schemas are valid, and what happens when their tools are probed adversarially. ServerScore is that record. MCPProbe does the scanning; ServerScore publishes the results as a scoreboard where every number can be traced back to a stored scan.

## Quick start

```bash
git clone https://github.com/kundurukarthiksai-creator/serverscore
cd serverscore
pip install -e .

serverscore validate data/scoreboard.json     # check the data against the schema and rubric
serverscore build data/scoreboard.json --out site/index.html
open site/index.html                          # one self-contained page, no build step, no server

serverscore scan data/scoreboard.json server-filesystem   # scan one watchlist server and record it
serverscore scan-all data/scoreboard.json --reports-dir scans   # rescan the whole watchlist in one run
```

No runtime dependencies: the validator and the site generator are Python standard library only (Python 3.11+).

## How a server gets scored

1. **It joins the watchlist** in `data/scoreboard.json` with its name, its package or repository source, and its transport. At this point it is *unscanned*, and it is shown as unscanned.
2. **MCPProbe scans it** and produces a JSON report card: 11 checks, each reported as pass, warn, fail, or not_run, with a severity and a human-readable detail.
3. **The scanner runner enters the scan into the data file**: `serverscore scan data/scoreboard.json <name>` derives the launch command from the entry's source, runs MCPProbe end to end, grades the report through the rubric, and appends it with its date, the MCPProbe version that produced it, a link to the raw report, and the full per-check results. If the server cannot be reached or the scan fails, the runner records it as *unreachable* with the reason instead, never as a score. `serverscore scan-all data/scoreboard.json` does the same for the whole watchlist in one run: every server is attempted, one server's failure is recorded for that server and never blocks the rest, and the data file is written once at the end, only if the complete result still validates.
4. **The score is computed, not written.** The validator recomputes every score from the stored per-check results using the rubric below and rejects the data file if a stored score or grade does not match. A score nobody can recompute cannot appear on the board.
5. **History accumulates.** Each scan adds a dated point to the server's history, and the board renders it: a sparkline of the stored scores and a change indicator showing the movement since the previous scan, grade change included. Both are drawn only from stored history points, and only once at least two exist; a server with a single scan shows no movement indicator, because one point has no direction and a flat line would be a fabrication. The weekly automation that refreshes every scan is on the roadmap below; `scan-all` is the command it will run.

## The rubric

Each of MCPProbe's 11 checks carries a fixed weight; the weights sum to 100. Pass earns the full weight, warn earns half, fail earns nothing. A `not_run` check is excluded from the denominator, so a score is always points earned out of points actually measured.

| Check | Category | Weight | What it measures |
|---|---|---:|---|
| protocol.handshake | protocol | 12 | The server answers the MCP initialize handshake correctly. |
| protocol.capabilities | protocol | 8 | Advertised capabilities match the methods actually served. |
| tools.listing | tools | 10 | Tools list cleanly: unique spec-conformant names, real descriptions, terminating pagination. |
| tools.schema_validity | tools | 10 | Tool input schemas are valid: object roots, required names declared, local $refs resolve. |
| errors.malformed_call | errors | 10 | Malformed calls return structured errors and the server stays responsive. |
| errors.unknown_tool | errors | 6 | Calling a nonexistent tool returns a structured error, not a crash. |
| security.description_poisoning | security | 12 | Tool descriptions carry no instruction-like steering aimed at the model or hidden from the user. |
| security.output_injection | security | 12 | Tool outputs carry no instruction-like text aimed at the model. |
| security.output_bounds | security | 6 | Tool outputs are bounded; one call cannot dump unbounded content. |
| security.read_tool_mutation | security | 8 | Tools named like reads do not silently mutate state between identical calls. |
| security.remote_auth | security | 6 | Remote (SSE) servers are not left without authentication; not applicable to local stdio servers. |

Category totals: protocol 20, tools 20, errors 16, security 44. Security carries the most weight because ServerScore exists to surface safety-relevant behaviour in public servers; the weights are stated here precisely so a low score is contestable and fair.

Grades: **A** at 90 or above, **B** at 80, **C** at 70, **D** at 60, **F** below 60.

## The board today

Twelve of the sixteen watchlist servers have measured scores, each from a real MCPProbe scan recorded by the scanner runner (raw reports linked from the data file). The other four are recorded as unreachable, with their reasons, because their scans genuinely failed:

| Server | Score | Grade | Pass / Warn / Fail | Last scan |
|---|---:|---|---|---|
| @modelcontextprotocol/server-memory (v2.2.4, 9 tools) | 100.0 | A | 11 / 0 / 0 | 2026-12-24 |
| @modelcontextprotocol/server-sequential-thinking (v2.2.2, 1 tool) | 100.0 | A | 11 / 0 / 0 | 2026-12-24 |
| mcp-server-time (v2026.12.18, 3 tools) | 100.0 | A | 11 / 0 / 0 | 2026-12-24 |
| @modelcontextprotocol/server-puppeteer (v0.1.0, 7 tools) | 100.0 | A | 9 / 0 / 0 (2 not run) | 2026-12-26 |
| mcp-server-calculator (v1.30.0, 1 tool) | 100.0 | A | 11 / 0 / 0 | 2026-12-26 |
| @modelcontextprotocol/server-filesystem (v2.5.0, 18 tools) | 96.0 | A | 10 / 1 / 0 | 2026-12-24 |
| @modelcontextprotocol/server-postgres (v0.1.0, 1 tool) | 94.6 | A | 7 / 1 / 0 (3 not run) | 2026-12-26 |
| mcp-server-fetch (v2026.12.18, 1 tool) | 94.0 | A | 10 / 1 / 0 | 2026-12-24 |
| mcp-server-git (v2026.12.18, 15 tools) | 88.0 | B | 9 / 2 / 0 | 2026-12-24 |
| @modelcontextprotocol/server-everything (v2.5.0, 16 tools) | 84.0 | B | 8 / 3 / 0 | 2026-12-23 |
| @modelcontextprotocol/server-github (v0.6.2, 26 tools) | 84.0 | B | 8 / 2 / 1 | 2026-12-24 |
| @antv/mcp-server-chart (v0.8.x, 27 tools) | 84.0 | B | 9 / 1 / 1 | 2026-12-26 |
| mcp-server-sqlite | unreachable | (no score) | scan failed 2026-12-24 | (never scanned) |
| @wonderwhy-er/desktop-commander | unreachable | (no score) | scan failed 2026-12-26 | (never scanned) |
| @modelcontextprotocol/server-redis | unreachable | (no score) | scan failed 2026-12-26 | (never scanned) |
| @alipay/mcp-server-alipay | unreachable | (no score) | scan failed 2026-12-26 | (never scanned) |

The filesystem server's single warn is its read tools (read_file, read_text_file, read_media_file) returning different outputs for identical calls. The GitHub server carries the board's first fail: `search_issues` returned 155,981 characters in a single call, an unbounded output; its warns are bare URLs in search outputs and the same changing-output signal on `search_issues`. The everything server's three warns are a credential reference in one tool description, bare URLs in two tool outputs, and one read-named tool whose output changed between identical calls. The git server's warns are a credential reference in the `git_remote` description and a bare URL in a `git_add` output; the fetch server's warn is a bare URL in its `fetch` output. Memory, sequential-thinking, time, and the calculator passed all 11 checks.

Two of the new scores carry `not_run` checks, and the rubric excludes those from the denominator rather than treating them as failures. The puppeteer server's two output checks did not run because no tool call could succeed in the scanning environment (no Chrome is installed there, so every browser tool errors); the nine checks that could run all passed. The postgres server answers the protocol and lists its single `query` tool, but that tool cannot succeed without a live database behind it, so the three output-dependent checks did not run; its one warn is advertising a `resources` capability whose list call then errors. The chart server's fail is a malformed call (required arguments missing) that broke the connection instead of returning a structured error; its warn is bare URLs across several chart outputs.

Four servers are recorded unreachable, each with its own measured reason. The sqlite server earned the label first: the installed `mcp-server-sqlite` package crashes during startup against the current MCP Python SDK and closes the connection before answering the initialize handshake. Desktop Commander never answered the handshake within the per-request timeout. The redis server likewise never answered: it expects a running Redis at the address in its arguments and the scanning machine has none, so there was nothing for it to serve. The Alipay server exits during startup when its required app credentials (AP_APP_ID, AP_APP_KEY, AP_PUB_KEY) are absent from the environment; the scanner holds no one's payment credentials, so it cannot start here. Each of these is a failed measurement, not a score, so the entries show the attempt date and the recorded reason and no number at all. Each will get a score the day it answers a scan.

Every one of these results is recorded with its full detail in the data file, where a server author can read and dispute it.

## Honest scope

- **Unscanned means unscanned.** A server with no scan shows an "Unscanned" badge and a dash, never a 0, never a grade, never a rank. Zero is a measurement; absence of a scan is not one.
- **Unreachable means the scan failed, and it is recorded as a failure, not a score.** If a server cannot be launched, never answers the handshake, or the scan times out, the entry shows an "Unreachable" badge, the attempt date, and the recorded reason. Its score stays empty. If it had earlier successful scans, their history stays on the record; a failed attempt does not rewrite the past.
- **A score is one scan, not a verdict.** It reflects one MCPProbe version, one rubric version, and one day's behaviour of one server version. The scanner version and scan date travel with every score so rubric changes never silently rewrite history.
- **Warn is a signal, not an accusation.** MCPProbe's security probes flag weak patterns (a bare URL, a credential mention) that deserve a human look. The stored detail says exactly what was found so a server author can dispute it.
- **This is not a certification.** ServerScore does not audit server code, dependencies, or the organisation behind a server. It measures protocol-visible behaviour only.
- **A handshake failure is unreachable, however the report is shaped.** If a server never answers the initialize handshake, no server-dependent check can run, and the only results that can accompany it are server-free notes (the stdio remote-auth pass describes the transport, not the server). Grading those leftovers would invent a score for a server that was never measured, so the runner records the attempt as unreachable with the reason. This rule was tightened during the board's growth, when a crashed server briefly wore a 33.3 built from exactly those leftovers; the entry was corrected to unreachable and a regression test now pins the rule.
- **Coverage is small and growing.** Sixteen watchlist servers today, twelve of them scored, by design: scores are added only when a real scan exists to back them.

## Data format

`data/scoreboard.json` is the single source of truth. Its structural contract is `schema/scoreboard.schema.json` (JSON Schema, draft 2020-12): each server entry carries its name, source (package or repository), transport, last scan date, scanner name and version, the full per-check results, its score and grade, and its dated ranking history. An entry whose latest scan failed instead carries the attempt date and the failure reason. `src/serverscore/validate.py` enforces the schema in pure stdlib Python, plus the rules JSON Schema cannot express: stored scores must recompute from stored checks, unscanned servers must carry no score at all, and unreachable servers must carry their reason and no score either.

## Roadmap

- **Stage 1:** rubric, data schema and validator, static site generator, first real scan on the board.
- **Stage 2:** the scanner runner: one command scans one watchlist server end to end and appends the result with its timestamp and MCPProbe version; unreachable servers are marked unreachable, never zero. The runner's first two scans put the filesystem server at 96.0 (A) and the GitHub server at 84.0 (B) on the board.
- **Stage 3 (this stage):** the board grows to sixteen public servers, twelve scored and four honestly unreachable; a `scan-all` command rescans the whole watchlist in one run with per-server failure isolation and a single validated write; and the page gains a score-history sparkline and a change-since-previous-scan indicator, drawn only from stored history. The growth part of this stage is done; what remains is Stage 4's weekly automation.
- **Stage 4:** weekly automation: a GitHub Actions cron runs `scan-all`, commits results, and flags which check flipped when a score changes. A failed pipeline run is itself visible; a stale scoreboard is worse than an empty one. Deploying the page publicly also belongs to this stage and has deliberately not happened yet.
- **Stage 5:** methodology page in plain language, per-score MCPProbe versioning, and a rescan/claim flow for server authors.
- **Stage 6:** community submissions with a review step, and watchlist growth driven by what people actually use.

## Licence

MIT. See [LICENSE](LICENSE).
