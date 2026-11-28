# Building a Team Buddy: Orchestrating Knowledge, Investigations, and Agents from Slack

### How a small bot, a Markdown vault, and a few well-placed AI agents became a living memory for a platform team, at close to zero cost

*Reference code: https://github.com/tainagotgithub/team-buddy*

---

**TL;DR**

- **Orchestration over intelligence:** The bot (I call it the Brain) does not try to be smart. It routes: it knows where each piece of team knowledge lives and which agent is best suited for each job.
- **Documentation as a loop:** Docs stay alive because the same loop that answers questions also feeds the knowledge base. Notes become proposals, proposals become pull requests, and humans merge.
- **Delegated investigations:** Incident investigations are handled by an AWS DevOps Agent. The Brain provides team context, relays findings, and hands follow-up work to a coding agent (Devin) without ever holding that agent's credentials.
- **No dead ends:** When the vault has no answer, the Brain doesn't stop at "not found." It forwards the question to the DevOps Agent, which maps the live infrastructure it is connected to, and labels where each answer came from.
- **Read-only autonomy:** When an alert fires, the Brain relays the agent's investigation in four lines inside the incident thread, exactly once. It never acts on its own: paging, reports, and tickets require an explicit, confirmed request.
- **Bounded access:** Tools reach the agents through MCP servers that are strictly bounded, read-only, and allowlisted.
- **Tiered and capped models:** Our own model calls run on Amazon Bedrock in two pinned tiers (small for triage, stronger for narrative), protected by an input cap and a budget alarm. The Slack digest uses no model at all.
- **Peak mode with guardrails:** For Black Friday, a date-bounded "peak mode" has the Brain query Datadog through the agent and post a few highlighted lines every shift, backed by a deterministic veto so a model's "all healthy" never outranks a firing alert.
- **Near-zero idle cost:** The baseline bill is roughly the price of a single KMS encryption key.

---

## The Buddy We All Wished We Had

Every team has that one person who "just knows": who is on call, why a particular alert is noisy, where the runbook for the legacy database lives, or what was decided in last month's architecture review. That person is a single point of failure, and they are tired of answering the same question five times a week.

I wanted to give the whole team that person. A buddy that:

- answers from the team's own sources, and when those run out, asks an agent that can inspect live systems instead of guessing or giving up;
- keeps documentation alive instead of letting it rot;
- helps during an incident, right inside the thread where people are already working;
- delegates to specialist agents while keeping humans in charge of what gets merged.

The key word here is orchestration. The buddy is not one giant model; it is a coordinator.

## The Stack and How Each Piece Is Used

Before diving into the layers, here is the map. Every technology has a single responsibility, and only a few involve a model.

| Technology | What it does here | Model involved? |
|---|---|---|
| **Amazon Bedrock** (Converse API, Claude) | Daily distillation of git changes into proposals, a narrative summary written to the vault, and light triage (for example, turning a Slack thread into structured fields) | Yes, our own model calls run here |
| **AWS DevOps Agent** | Investigates incidents, maps connected infrastructure, and answers live questions (one chat per thread) | Yes, managed by AWS, separate from our Bedrock calls |
| **Coding agent (Devin)** | Opens draft PRs for documentation, bug fixes, and incident reports | Yes, supervised through the DevOps Agent |
| **MCP servers** | Give agents bounded, read-only access to logs and to the coding agent | No |
| **AWS Lambda** | A single function, routed by event type | No |
| **Amazon EventBridge** | A bus rule delivers investigation events; schedules trigger digests, handoffs, and peak flows | No |
| **API Gateway (HTTP API)** | Receives chat webhooks, with signature verification and throttling | No |
| **Amazon S3** | Post-once idempotency claims (conditional writes), small JSON state, and the vault mirror | No |
| **SSM Parameter Store + KMS** | Secrets stored as SecureString; one customer-managed key, dedicated to this system and shared with nothing else, encrypts the function environment, logs, and buckets | No |
| **Terraform + GitHub Actions (OIDC)** | Infrastructure as code; collectors, distillation, and deploys run with short-lived credentials, never static keys | No |
| **Slack, PagerDuty, Datadog, a task board, a calendar** | The team's world: chat and modals, on-call and incidents (read-only, plus gated paging), metrics, tasks, and meetings | No |
| **Git + Markdown (Obsidian to browse)** | The knowledge vault, its version history, and the human review gate | No |

### Amazon Bedrock: Two Tiers, Pinned, Capped

All of the Brain's direct model calls go through the Bedrock Converse API, from two places:

- **Scheduled CI jobs.** A job assumes an AWS role via OIDC, reads only the git diff since the last run, and calls a model to distill the changes into PR proposals or to write a narrative summary for the vault.
- **The Brain Lambda.** Small, fast calls for extracting structured fields from a Slack thread or performing light classification.

Four habits keep cost and behavior predictable:

1. **Two tiers, chosen by role.** A small, inexpensive model handles triage (classification, signal versus noise, structured extraction), while a stronger model handles narrative and distillation. The code requests a role (`triage` or `generation`); the specific model IDs live in config.
2. **Pinned inference profiles, never floating aliases.** A floating alias can silently change model behavior underneath you.
3. **An input cap per job.** If a scoping bug tries to sweep the entire corpus into a prompt, the job fails loudly before burning budget.
4. **A service-scoped budget alarm.** Because Bedrock spend cannot always be attributed through resource tags, we rely on forecasted-spend alerts scoped to the service.

Three gotchas worth knowing before you build:

- Newer models sometimes reject parameters that older ones accepted (such as temperature).
- The first content block in a response may be a reasoning block, so `content[0]["text"]` will eventually throw an error.
- The very first call to a newly enabled model can fail with an access error for a few minutes while permissions propagate. Always test with a real invocation rather than trusting a model list.

**What Bedrock is not used for:** the Slack digest (deterministic code), event routing, deduplication, and relaying investigation summaries. Those are plain code by design.

## Layer 1: The Vault (The Team's Memory)

```
sources          collectors        vault                  the Brain (Slack)
(pager, board,   (no LLM)          (markdown + git)       (orchestrator)
 repos, wiki)
      │               │                 │
      └──────────────►│  state/*.md     │──► daily digest
                      │  reference/*.md │──► "check <topic>" (cited search)
                      │  systems/       │──► context for agent chats
                      └────────────────►│──► proposals (PRs)
```

The knowledge pipeline never lets an LLM talk directly to an external data source. Collectors fetch data, write a Markdown file with front matter and a `generated_at` timestamp, and stop. The model only ever reads those Markdown files.

Because the vault is plain Markdown in Git, it is browsable in Obsidian and readable by any agent. This constraint pays off in five ways:

- **Predictable cost.** Model inputs are files you control, and only the git diff goes into distillation, not raw, unbounded API payloads.
- **Isolated failures.** A broken collector results in a single stale file, which `generated_at` plus a staleness alarm immediately flags.
- **Least privilege.** The model holds no credentials for external sources, so text coming from a source cannot steer it into a live system. At worst, it proposes a pull request.
- **Auditability.** Everything the model saw is a timestamped file committed in Git.
- **Testability.** Collectors are plain, deterministic code you can unit-test without an LLM.

The trade-off is freshness and interactivity: the vault can be hours old and cannot answer live questions. Live questions go to the DevOps Agent, a separate tool that reaches production telemetry through bounded, read-only doors (Layer 5) and whose credentials the Brain never holds.

Retrieval is deliberately boring and bounded. The Brain reads a one-line-per-document index, expands internal jargon through a glossary (since internal codenames mean nothing to keyword search), opens at most five files, and cites the file path and timestamp for every claim. A direct vault lookup is honest when it finds nothing, but that is rarely where the conversation ends (see Layer 3).

Finally, external documentation is mirrored verbatim, never summarized. A summary is cheaper to read but impossible to trust; a verbatim copy lets the answer link directly to the source, where a human can fix it.

## Layer 2: Documentation That Stays Alive

Docs rot because updating them is a separate chore. The Brain turns everyday conversation into documentation, gated by human review:

- **Notes from the thread.** Typing `@brain note: the primary DB failover takes about 90 seconds` drops a note into an inbox. An hourly job moves it into the vault, and a daily distillation job reads the git diff and proposes, as a pull request, where that knowledge belongs.
- **Curated files are PR-only.** System overviews, runbooks, and the glossary hold human judgment. Automation proposes changes; an engineer reviews the diff like a colleague's PR and verifies claims against sources. That merge is the one mandatory human step. It is a guardrail, not an oversight.
- **Agent-written docs, Brain-shaped structure.** When asked for a new documentation page, the Brain infers the page type, section, file path, and slug from sibling pages, applies templates and lint rules, and hands the task to a coding agent to open a draft PR.
- **The glossary as an alias map.** Every new system gets a glossary entry, because retrieval quality is directly capped by how well the bot understands team jargon.

The result is a loop instead of a static library: ask, answer, note, distill, review, merge, answer better.

## Layer 3: Investigations with the DevOps Agent

The AWS DevOps Agent handles the heavy lifting during incidents. Given an alert, it digs through logs, metrics, and recent deployments to summarize cause, impact, and next actions. That requires judgment, so it belongs to a model. The Brain's job is everything around it.

**Inject team context.** A fresh agent chat knows nothing about your estate. When the Brain starts one, it injects what a seasoned teammate would bring: relevant glossary terms, an excerpt of the system's vault page, and who is currently on call. The same question yields a dramatically better answer.

**Route by event and by question.** Completed investigations emit events onto a bus. The Brain matches each event to the right agent space and posts a four-line summary in the incident thread: a header with the title and severity, then cause, impact, and action. Inside a thread, `@brain <question>` opens a dedicated agent chat per thread and keeps its state for follow-ups. Explicitly naming a space overrides the default routing.

**No dry "not found."** The vault only knows what someone wrote down; the infrastructure knows what is actually running. When a question has no answer in the vault, free-form queries go straight to the DevOps Agent, which maps the infrastructure it is connected to (components, accounts, regions, compute, and upstream and downstream dependencies). Asking `@brain topology of <app>` fetches this map without starting a full investigation, and points to the vault page when one exists. Every answer says whether it came from the vault or from the live agent.

**Be honest about latency.** An agent chat answer can take a minute or more, while Slack expects an acknowledgment in seconds. The Brain reacts with an emoji immediately, hands off to an asynchronous invocation, and for slow answers posts "still digging" while polling on a bounded interval. No worker fleet, no extra queues.

**Self-check, once.** If an agent's answer admits missing data ("I cannot confirm"), the Brain posts the initial response immediately, then asks the agent once, in the same chat, to fetch the missing piece. The result appears below as "Checked again."

**Close the loop.** The agent also generates recommendations. A weekly evaluation is posted in the digest thread with interactive actions (accept, reject, done, create a card) so good advice becomes tracked work. In an incident thread, the Brain can also ask the agent to draft the incident report in the team's template, which the coding agent can then open as a draft PR.

### When an Alert Fires: What the Brain Does on Its Own

Nobody types a command when a pager goes off, so this flow has to run without a human. It executes in five steps, and only the middle ones belong to the Brain:

```
monitor fires ─► pager incident ─► alert posted in the team channel
                       │
                       └─► DevOps Agent investigates (its own integration)
                                    │  "Investigation Completed" event
                                    ▼
          Brain ─► ignore spaces it does not know about
                ─► claim the task id (so a duplicated event posts once)
                ─► read the task and its journal, drop the noise
                ─► build four lines, no extra model call
                ─► find the incident thread ─► post (shadow or live)
```

1. **The agent investigates, not the Brain.** The alert creates an incident, and the DevOps Agent picks it up through its own integrations. The Brain does not start, steer, or second-guess the investigation.
2. **The Brain wakes up on completion.** An investigation typically takes 10 to 15 minutes. When the completion event reaches the bus, the Brain wakes up, so the message lands when the analysis is ready, not when the alert fires. Events from spaces that are not on the list are logged and ignored.
3. **It filters before speaking.** A conditional write claims the task ID to guarantee one post per investigation. Linked sub-tasks and the agent's internal housekeeping tasks, which have no incident behind them, are suppressed. For cloud-provider health events, a "no impact" finding is dropped entirely, because silence is the most useful answer.
4. **It posts four lines in the right thread.** A header with title and severity, then cause, impact, and action, taken from the agent's own summary card and cleaned, not rewritten by a model. The thread is the latest message in the space's channel that mentions the incident ID within the last three days of history, falling back to the channel root. A standard bot token is enough.
5. **It remembers the link.** The Brain stores which investigation that thread belongs to. When an engineer replies `@brain why this shard count?`, the question goes to the same space with the investigation ID as context, instead of starting from scratch.

In the background, the next shift handoff counts the incident (grouped, with how many were resolved and what is still open), and the next morning's digest links the latest update from each incident thread.

**What it deliberately does not do automatically.** Reading and relaying are automatic; acting is not. The Brain never pages anyone, opens an incident report, creates a card, or modifies infrastructure on its own. Paging goes through a modal form and an explicit confirmation by the requester; reports are drafted on request; and mitigations are always suggested, with a ready-to-run command for a human to execute. An alert should wake the buddy up, not hand it the keys.

The whole automatic path, from event to thread, is a few dozen lines in the reference repo (`investigation.py`): the noise filter, the claim, the four-line summary, the thread lookup, and shadow mode, all testable offline.

### A Real Case: Root Cause in One Thread

An anonymized example from a peak-season afternoon. Names, numbers, and times are generalized.

The alert: the history list length on a primary database cluster had crossed three million and was still climbing. That metric counts the undo records the database has not been able to purge yet, and when it grows, something is usually holding a snapshot open.

While the DevOps Agent worked, it added its findings as notes on the incident, so anyone could follow along in real time:

- **Findings, one at a time.** It first checked whether a long transaction was open on the writer. It was not. Then it found a long read on a *reader*: in this kind of cluster, readers share storage with the writer, so a slow read on a reader can stop the writer from purging. It pointed to the evidence: the metric had dropped each time a long run ended, then climbed again with the next one.
- **A named root cause.** A scheduled batch job was running an unindexed query on the reader, scanning about 144 million rows over roughly 90 minutes to return fewer than fifteen. It added that more than twenty earlier occurrences of the same alarm had the same cause.
- **A mitigation plan, not an action.** Wait for the scan to finish, about a dozen minutes away. Only if the metric was still rising afterwards, or writer latency got worse, cancel that one statement on the reader (not the connection, which keeps the cancellation reversible). It explained why waiting was safe: writer latency was flat, the server's own timeout would not cut the scan short, and nothing pointed to customer impact. It also stated that the plan had passed a safety evaluation and that nothing had been run.

What the Brain posted in the incident thread when the investigation completed:

```
Investigation complete · primary database: history list length > 3M · high
Cause:  A scheduled batch job runs an unindexed JSON_EXTRACT query on the reader.
Impact: Writer latency stayed normal, and nothing points to customer impact.
Action: Wait for the scan to end so the metric drops on its own; only if it is
        still rising after the deadline or latency worsens, cancel the query on the reader.
```

Below the four lines, two one-line prompts: open an incident report from this investigation, or leave a checkmark so the next digest lists only the investigations nobody has looked at.

Then the on-call engineer wrote "recheck this alert," and the answer is a model of honesty. *"The alert is not clear yet. The value dropped, but it is rising again."* It reported the peak and the drop, the rate of climb, and when a new alert could fire given the monitor's 20-minute rule. It said "I think a new scan started. I did not confirm this," and ended with "the cause stays the same; the investigation has not changed."

That is what I mean by human and easy. A root cause in one sentence, a safe next step, the evidence one click away, and a clear line between what was observed and what is only suspected. All of the reasoning is the agent's. The Brain's contribution is putting it in the right thread, once, with the right context, and keeping the conversation going in the same place.

## Layer 4: Talking to Devin Without Handing Over the Keys

Some follow-up work requires writing code: a bug fix, a new docs page, or an incident report. That belongs to a coding agent like Devin. Two design choices keep this boundary safe.

**No credentials in the Brain.** The DevOps Agent reaches Devin through a hosted MCP server behind a small authenticating reverse proxy. Callers present an endpoint token, and the proxy swaps it for the real API key upstream. Nobody who talks to the proxy ever sees the key.

**Supervision through a trusted intermediary.** When an agent answer carries a Devin session link, the Brain keeps asking the same DevOps Agent chat, roughly once a minute for up to an hour, "what did Devin do since the last check?", and posts the report in the thread. The protocol is tiny: `NO_UPDATE` posts nothing, while `DONE` and `WAITING` stop the loop. When Devin opens a pull request, the thread is asked whether it may go for approval, and one reply sends it on.

One rule I would put on a poster: whenever a prompt needs a case ID, an owner, or a ticket number that must come from a human, instruct the model to leave an explicit TODO and ask. A plausible-looking placeholder is far worse than a blank.

## Layer 5: Other Tools as Bounded MCP Servers

Agents become useful when they can reach your data, and dangerous for the same reason. When we exposed log search to the agent through an MCP server, we spent most of the effort on guardrails:

| Guardrail | What it prevents |
|---|---|
| Task-oriented tools (summarize errors, find by trace ID, compare periods, get samples) instead of raw query access | The agent writing arbitrary, expensive queries |
| Index allowlist, enforced in application code **and** in IAM | A code bug widening the reach |
| Read-only verbs exclusively | Any accidental or malicious write |
| Mandatory filters appended to every query | Numbers that disagree with the rest of the company |
| Hard caps on time window, rows, buckets, samples, and text length | Bulk retrieval and cost spikes |
| Field allowlist plus redaction of secrets, tokens, e-mails, and personal identifiers | Leaking a newly indexed field by default |
| Reserved concurrency and API throttling | A runaway agent loop becoming a cluster incident |
| Tool allowlist on the agent association | A newly added tool being callable by accident |
| Uniform evidence contract (time range, count, first failure, top error, services, IDs) | Findings that cannot be checked against the numbers |

The agent supplies parameters; the server builds the query. That single sentence sums up most of the security model.

## Layer 6: Peak Mode, the Week the Buddy Watches Datadog for You

During Black Friday week, nobody can afford to squint at eight dashboards every hour. So we taught the Brain a seasonal trick: read the monitoring system, decide what deserves attention, and post a concise summary in one shared place. No new infrastructure, just a few scheduled flows.

**Activated by calendar, not by deploy.** A *period* (name, start and end dates, Slack channel, shift roster, and focus services) lives in a config file. Outside that window every peak flow is a no-op, so the schedules can stay enabled all year. Starting peak season is a pull request and an apply; ending it means doing nothing.

Peak mode adds three layers of signal.

### 1. A Metrics Line, Three Times a Day

Mid-shift, the Brain asks the DevOps Agent, which can read Datadog monitors and run metric queries, for **exactly two lines**, one per stack:

```
Peak Season Monitoring - Infra Overview · 13:00 · Nov 28
stack-a: ec2 12/12 · tasks 36 · cpu 42% · stream lag 12s · replica lag 0ms
stack-b: ALB 5xx 0 · API err 0.001% · ec2 8/8 · cpu 30%
```

Almost all of the work lives in the prompt, which reads like an engineering spec:

- **Strict priority order.** Instance health first (running versus desired, healthy targets), then saturation of the hot paths (service CPU and memory, database CPU, replica lag, queue and stream lag).
- **Isolated error rates.** Error rates sit on one line only, so nobody compares apples to oranges.
- **No raw counter noise.** A metric like "connections 1.2k" is omitted unless it is near a limit or abnormal, and if shown, it says so ("near max").
- **Play to the agent's tools.** The agent cannot open dashboards, only read monitors and run metric queries, so the prompt asks for the underlying monitor values.
- **Silence beats bad data.** If the agent returns nothing parseable, the post is skipped. A missing update is better than a misleading one.

### 2. Shift Handoffs with a Cloud Snapshot

Peak week runs on three shifts a day with a named roster. At each shift change, the Brain posts one structured handoff: who leaves and who arrives, incidents opened during the shift (grouped, with how many were resolved), what is still open, notes people replied after the previous handoff, and a **snapshot**: short check lines such as "Resource capacity: healthy," answered by the agent from Datadog.

My favorite part is what the Brain refuses to trust blindly:

- **A deterministic veto.** If the agent says "healthy" while an open alert matches that check's keywords (CPU, disk, memory), the Brain overrides it. Open alerts are deduplicated; resolved ones do not veto. A model's reassurance never outranks a firing alert.
- **A fallback.** If the agent fails or does not name a check, the Brain falls back to a keyword scan of the shift's incidents.
- **Alerts without a page.** Many monitors post to a channel without creating an incident. The handoff includes those too, linked to their Slack thread, so nothing lives only in scrollback.
- **Prompts tuned like code.** The snapshot prompt went through several review rounds: "report the metric that needs attention, with context," then "dashboards come back as real links, not names."

### 3. Watching What We Don't Own

Every 15 minutes, the Brain polls the public status pages of the dependencies the team leans on: cloud provider, monitoring, paging, chat, and code host. It posts **only when the state changes**: a wobble alerts once, a recovery alerts once. It is the same repeat-suppression idea as the digest, applied to the outside world, and it answers the first question of any incident: "is it us, or is it them?"

### What Peak Mode Taught Us

- **Rehearse early.** Every flow accepts a test flag and a pretend date, so we ran whole shifts days before the event.
- **Condense, then verify.** Let the agent read and summarize; let deterministic code decide whether the summary is believable.
- **Config outgrows the environment.** The roster and snapshot checks pushed the function's environment past the 4 KB limit, so they moved to the state bucket. A boring fix worth knowing about before the week, not during it.
- **Highlight, don't dump.** The goal was never "all the metrics." It was "the few numbers that deserve a human's eyes right now."

## Where the Brain Is Still Rigid

An honest limitation: the Brain is strict about words. Routing for `@brain` mentions is fully deterministic: ordered patterns and keyword lists, in English and Portuguese, with no model involved. "Details 3" and "detalhes do 3" match. "Item three" does not, because the pattern wants digits. "Verifica" matches, but a phrasing nobody listed does not. Every new way of asking is a pull request to a list, and the lists grow in two languages.

That rigidity was a choice, and it buys real things: routing is free, instant, predictable, and testable, and a request like "create a card" can never be triggered by a model's guess. It also fails gently. Anything that matches no pattern falls through to the DevOps Agent, so the person gets an answer instead of an error. What they lose is the specialized route: the cited vault lookup, the certificate check, the card form.

The next step is to layer flexibility on top without giving up the guarantees:

1. **Normalize first.** Lowercase, strip accents, turn number words into digits. This alone fixes "item three" and a lot of typos for free.
2. **Rules still go first.** Known phrasings resolve instantly, with no model call.
3. **A small model as a safety net.** When no rule matches, the cheap triage-tier model classifies the message into a *closed list* of intents and returns JSON. An intent outside the list, invalid JSON, or low confidence falls through to the safe default, the agent.
4. **Side effects still need a human.** If the model proposes "create a card" or "page the on-call," it is only a proposal; the existing confirmation form decides. A model may suggest an action, never trigger one.
5. **Log what fell through.** Unmatched phrasings, sampled and redacted, tell you which rules to add. The model is the net; the rules are the ratchet, so the system gets cheaper and more predictable over time instead of more dependent on a model.

**The same rigidity hides in the peak-mode snapshot.** The veto matches an alert's title against keywords such as CPU, disk, and memory. When an alert is worded differently ("processor saturated"), the keyword misses it, and a model's "all healthy" can slip through, which is the one failure the veto exists to prevent. The fixes, now implemented, follow the same layers:

- **Aliases as data.** Each check declares looser phrasings in config, next to its keywords, mined from the alert titles people actually see ("free storage space," "row lock time," "5xx"). Adding one is a reviewed config change, not a regex scattered through the code.
- **A shared vocabulary.** A small glossary of the team's alert jargon, with mixed Portuguese and English phrasings and monitor-specific terms, is injected into the prompts the agent sees, so variations of the same thing map to the same meaning.
- **A model fallback that can only add.** Alerts that match no check by keyword go, in one batched call, to the agent, which answers one line per alert: a check name from a closed list, or "none." Only names from that list are accepted, and the result can only widen what the veto sees, never narrow it. If the call fails, the behavior is exactly what it was before, and when every alert already matched, the call is skipped. A side effect of the closed list is that an alert title, which is untrusted text, can at worst be mapped onto a check, never make the system do something else.

A rule of thumb that came out of this: when a model sits next to a safety check, let it make the check stricter, never looser.

The reference repo shows these patterns in `intent.py`, `aliases.py`, and `peak.py`.

## Writing Knowledge for an Agent, Not for a Human

A surprising amount of the "documentation" in this system is read by models: skills, memories, and custom agent prompts, all versioned as Markdown in Git and linted in CI. We settled on a simple rule for what to capture:

| You have... | Create a... |
|---|---|
| A short, universal fact or rule ("this account hosts the reporting workloads") | **Memory**, loaded into every chat, so keep it to a few lines |
| A repeatable, conditional workflow ("when alarm X fires, do A, then B; if C, do D") | **Skill**, loaded on demand by relevance |
| A task that must run on its own, on a schedule | **Custom agent**, like the twice-daily shift handoff |

And five golden rules for writing skills that I now apply everywhere:

1. **Write for the model.** Explicit conditions, concrete resource names, no ambiguous pronouns.
2. **Scope before acting.** Step 0 identifies the tenant, account, and region before any query.
3. **Separate observation from conclusion.** "Latency was *observed* during the spike," never "the spike *caused* it." Label hypotheses and say how to confirm them.
4. **Declare what the agent cannot do.** If there is no tool for a step, deliver the manual path to the engineer. Mitigation is always *suggested*, never "I will execute."
5. **Investigate in layers.** Quick confirmation first, hypotheses second, impact third, then mitigation and the structural fix.

## The Guardrails That Make It Safe to Ship

- **Post once.** Event buses deliver at least once. Before every post, the worker claims a key with a conditional write; the first writer wins, and a failed post releases the claim.
- **Say it once.** The digest remembers what it already reported. New or changed items show in full; unchanged ones collapse into "still pending: N."
- **Shadow before live.** Summaries first went to a test channel with a link to where they would have landed. We compared them with what a human would write, fixed the cleanup rules, then went live, one space at a time.
- **Bound everything.** Concurrency caps, no async retries, an input cap per job, and a budget alarm on *forecasted* spend.
- **Pin models and parse defensively.** Pin inference profile versions, and never assume `content[0]` is a text block.
- **Humans merge.** Always.

## Why It Costs Almost Nothing

"Close to zero" was a constraint from day one:

- **A single function** routed by event type, so no always-on compute.
- **No database.** Idempotency relies on tiny S3 objects; conversation state rides in Slack message metadata.
- **No extra queues.** Conditional S3 claims plus asynchronous invocations cover it.
- **One KMS key** dedicated to this system, instead of one per resource, with S3 Bucket Keys to cut request volume. That key is the fixed cost, about a dollar a month.
- **Lifecycle rules** that expire old claims and abort incomplete multipart uploads.
- **Model discipline.** The Slack digest uses no model; models are invoked only where judgment earns its price, at cents per run.

**On the single key.** One key per system is a cost decision, not a security shortcut, and it only works if the key is tightly held:

- It is dedicated to this system. Nothing else in the account uses it.
- The key policy lists explicit actions instead of a wildcard, and keeps administration separate from use.
- Use goes only through the IAM policies of the two roles that need it: the function and the CI job.
- The logging service may use it only for this system's own log groups, enforced with an encryption-context condition.
- Rotation is on, and deletion has a waiting period.

The trade-off is blast radius: everything under that key shares its fate. If two teams or two data classifications ever share the system, split the key. At a dollar a month, that is an easy call to make later.

## What I Would Tell My Past Self

1. **Orchestrate, don't reason.** Every time the Brain tried to be clever, it got worse. Let the specialist agents reason; let the Brain route, remember, and relay.
2. **Treat documentation as a loop, not a library.** If answering questions doesn't feed the docs, the docs will rot.
3. **Never hand an agent a key.** Give it a bounded, read-only door instead.
4. **Make every AI action bounded, visible, and repeatable-once.**
5. **Never leave a dry "not found."** Say where an answer came from, and when the vault is empty, hand the question to an agent that can look. If even the agent cannot confirm, say that plainly instead of guessing.
6. **Never let a model's reassurance outrank a signal.** Summaries are inputs; a firing alert is a fact.
7. **Build seasonal behavior as configuration.** A date window in a config file beats a special deploy for every big event.
8. **Rules are a great start and a poor ceiling.** Deterministic routing gave us predictability, but people do not talk in keyword lists. Keep the rules, add a model as a safety net for phrasing, and keep humans on every side effect.

I turned the core patterns into a small, dependency-free reference repo you can run in a minute: post-once claims, the repeat memory, cited retrieval that escalates instead of giving up, webhook verification, two-tier model calls, the alert-to-thread path, the peak-mode veto, and a bounded tool door. Some pieces are skeletons you plug your own integrations into. No cloud integrations, no credentials.

*https://github.com/tainagotgithub/team-buddy*

## Credits

This was not a solo effort. Nano had a major part in it: he designed the vault, the structure that tells every file where it lives, who writes it and how it is read. Much of what is described here exists because of that design and his judgment. Thank you, Nano.

---

*Tags: Knowledge Management, AI Agents, DevOps, Platform Engineering, AWS*
