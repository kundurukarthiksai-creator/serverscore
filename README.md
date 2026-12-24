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
```

No runtime dependencies: the validator and the site generator are Python standard library only (Python 3.11+).

## How a server gets scored

1. **It joins the watchlist** in `data/scoreboard.json` with its name, its package or repository source, and its transport. At this point it is *unscanned*, and it is shown as unscanned.
2. **MCPProbe scans it** and produces a JSON report card: 11 checks, each reported as pass, warn, fail, or not_run, with a severity and a human-readable detail.
3. **The scanner runner enters the scan into the data file**: `serverscore scan data/scoreboard.json <name>` derives the launch command from the entry's source, runs MCPProbe end to end, grades the report through the rubric, and appends it with its date, the MCPProbe version that produced it, a link to the raw report, and the full per-check results. If the server cannot be reached or the scan fails, the runner records it as *unreachable* with the reason instead, never as a score.
4. **The score is computed, not written.** The validator recomputes every score from the stored per-check results using the rubric below and rejects the data file if a stored score or grade does not match. A score nobody can recompute cannot appear on the board.
5. **History accumulates.** Each scan adds a dated point to the server's history, so the board shows how a score moved, not just where it sits today. The weekly automation that refreshes every scan is on the roadmap below; the data format already carries everything it needs.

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

All three watchlist servers have measured scores, each from a real MCPProbe scan recorded by the scanner runner (raw reports linked from the data file):

| Server | Score | Grade | Pass / Warn / Fail | Last scan |
|---|---:|---|---|---|
| @modelcontextprotocol/server-filesystem (v2.5.0, 18 tools) | 96.0 | A | 10 / 1 / 0 | 2026-12-24 |
| @modelcontextprotocol/server-everything (v2.5.0, 16 tools) | 84.0 | B | 8 / 3 / 0 | 2026-12-23 |
| @modelcontextprotocol/server-github (v0.6.2, 26 tools) | 84.0 | B | 8 / 2 / 1 | 2026-12-24 |

The filesystem server's single warn is its read tools (read_file, read_text_file, read_media_file) returning different outputs for identical calls. The GitHub server carries the board's first fail: `search_issues` returned 155,981 characters in a single call, an unbounded output; its warns are bare URLs in search outputs and the same changing-output signal on `search_issues`. The everything server's three warns are a credential reference in one tool description, bare URLs in two tool outputs, and one read-named tool whose output changed between identical calls. Every one of these is recorded with its full detail in the data file, where a server author can read and dispute it.

## Honest scope

- **Unscanned means unscanned.** A server with no scan shows an "Unscanned" badge and a dash, never a 0, never a grade, never a rank. Zero is a measurement; absence of a scan is not one.
- **Unreachable means the scan failed, and it is recorded as a failure, not a score.** If a server cannot be launched, never answers the handshake, or the scan times out, the entry shows an "Unreachable" badge, the attempt date, and the recorded reason. Its score stays empty. If it had earlier successful scans, their history stays on the record; a failed attempt does not rewrite the past.
- **A score is one scan, not a verdict.** It reflects one MCPProbe version, one rubric version, and one day's behaviour of one server version. The scanner version and scan date travel with every score so rubric changes never silently rewrite history.
- **Warn is a signal, not an accusation.** MCPProbe's security probes flag weak patterns (a bare URL, a credential mention) that deserve a human look. The stored detail says exactly what was found so a server author can dispute it.
- **This is not a certification.** ServerScore does not audit server code, dependencies, or the organisation behind a server. It measures protocol-visible behaviour only.
- **Coverage is small and growing.** Three scored servers today, by design: scores are added only when a real scan exists to back them.

## Data format

`data/scoreboard.json` is the single source of truth. Its structural contract is `schema/scoreboard.schema.json` (JSON Schema, draft 2020-12): each server entry carries its name, source (package or repository), transport, last scan date, scanner name and version, the full per-check results, its score and grade, and its dated ranking history. An entry whose latest scan failed instead carries the attempt date and the failure reason. `src/serverscore/validate.py` enforces the schema in pure stdlib Python, plus the rules JSON Schema cannot express: stored scores must recompute from stored checks, unscanned servers must carry no score at all, and unreachable servers must carry their reason and no score either.

## Roadmap

- **Stage 1:** rubric, data schema and validator, static site generator, first real scan on the board.
- **Stage 2 (this stage):** the scanner runner: one command scans one watchlist server end to end and appends the result with its timestamp and MCPProbe version; unreachable servers are marked unreachable, never zero. The runner's first two scans put the filesystem server at 96.0 (A) and the GitHub server at 84.0 (B) on the board.
- **Stage 3:** the public leaderboard at full width: the initial 10 to 15 well-known servers scanned, per-server report cards, score history once a second scan exists.
- **Stage 4:** weekly automation: a GitHub Actions cron rescans the watchlist, commits results, and flags which check flipped when a score changes. A failed pipeline run is itself visible; a stale scoreboard is worse than an empty one.
- **Stage 5:** methodology page in plain language, per-score MCPProbe versioning, and a rescan/claim flow for server authors.
- **Stage 6:** community submissions with a review step, and watchlist growth driven by what people actually use.

## Licence

MIT. See [LICENSE](LICENSE).
