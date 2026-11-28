# team-buddy

A small, dependency-free reference for a **team buddy**: a chat bot that
orchestrates a markdown knowledge vault, an infrastructure investigation agent
and a coding agent, without a database and at close to zero cost.

It is a teaching sketch of the ideas, not a product. Python 3.10+, standard
library only.

> Independent, personal project. It illustrates general patterns and contains no
> employer code, data or configuration.

![Architecture](docs/brain-architecture.svg)

Read the story behind it in [`docs/medium-article.md`](docs/medium-article.md).

## Try it

```bash
make test    # unit tests, no network
make demo    # collect -> digest x3 -> re-run -> retrieval
```

## A quick taste

Run from the repo root with `PYTHONPATH=src`.

```python
from datetime import date
from opsbrain.claims import MemoryClaimStore, post_once
from opsbrain.repeat import Item, classify
from opsbrain.peak import Alert, Check, snapshot_line

# Post once: the bus delivers at least once, the message goes out one time.
claims, sent = MemoryClaimStore(), []
for _ in range(2):
    post_once(claims, "investigation/task-42", lambda: sent.append("summary"))
print(sent)                                    # ['summary']

# Say it once: shown when new or changed, collapsed when nothing changed.
memory = {}
for day, level in [(1, "14d"), (2, "14d"), (3, "7d")]:
    result = classify(memory, [Item("cert:api", level, "api certificate expires")], date(2026, 1, day))
    memory = result.memory
    print(day, [reason for _, reason in result.show] or "collapsed")
# 1 ['new']   2 collapsed   3 ['changed']

# A model's "healthy" never outranks a firing alert.
check = Check("Capacity", ("cpu", "disk"))
print(snapshot_line(check, "healthy", [Alert("a1", "High CPU on db-1", True)]))
# Capacity: 1 open alert(s), model said healthy (overridden)
```

## The shape

Knowledge pipeline. The model reads markdown and never talks to a source directly:

```
sources        collectors        vault              consumers
(APIs)         (no LLM)          (markdown + git)   (bot / LLM / human)

pager     ─┐
tickets   ─┼──► state/*.md ──────┐
repos     ─┘                     ├─► daily digest ─► chat
wiki mirror ───► reference/*.md ─┤
                                 └─► retrieval ─► (vault empty?) ─► infrastructure agent
```

Alert path. Reading and relaying are automatic; acting is not:

```
alert ─► pager incident ─► investigation agent works (its own integration)
                                    │  "completed" event
                                    ▼
   investigation.py   unknown space   ─► ignore
                      claim task id   ─► post once
                      noise filter    ─► drop linked, housekeeping and "no impact"
                      four lines      ─► header, cause, impact, action (no extra model call)
                      find the thread ─► post, live or in shadow mode
```

Live access goes through bounded, read-only doors (`mcp_guard.py`), and the bot
never holds the credentials of the agents it supervises.

## What is in the box

Status is either **implemented** (pure logic you can run and test) or
**skeleton** (an interface and the shape of the flow, to plug your own
integration into).

### Foundations

| Piece | File | Status |
|---|---|---|
| Post-once claims (atomic create-if-absent) | `claims.py` | implemented |
| Say it once, remind, forget | `repeat.py` | implemented |
| Front matter vault, `generated_at` | `vault.py` | implemented |
| Collector contract: fetch, write markdown, stop | `collector.py` | implemented (fake source) |
| Webhook signature verification | `slack_verify.py` | implemented |

### Knowledge and answers

| Piece | File | Status |
|---|---|---|
| Bounded, cited retrieval; escalate instead of a dry "not found" | `retrieval.py` | implemented |
| Route to an agent space, team context, vault first | `agent.py` | skeleton (bring your own `AgentClient`) |
| Intent routing: normalize, rules first, small-model safety net, human on side effects | `intent.py` | implemented (bring your own rules and model client) |
| Synonyms as config data, matched by normalized stems | `aliases.py` | implemented |

### Alerts and investigations

| Piece | File | Status |
|---|---|---|
| Alert to four lines in the right thread: filter, claim, summary, thread lookup, shadow mode | `investigation.py` | implemented (bring your own fetch and post) |
| Peak mode: period config, veto (aliases, add-only model fallback), change-only alerts | `peak.py` | implemented |
| Supervise a coding agent through the agent you trust | `supervise.py` | implemented protocol |
| Deterministic digest, Monday window | `newspaper.py` | implemented |

### Models, tools and entry point

| Piece | File | Status |
|---|---|---|
| Two model tiers, pinned ids, input cap, defensive parsing | `llm.py` | implemented (Converse API shape, bring your own client) |
| Bounded read-only tool door for agents | `mcp_guard.py` | skeleton (bring your own backend) |
| Event routed entry point | `handler.py` | skeleton |

## Design decisions

- **No database.** Idempotency state is tiny objects in a bucket; conversation
  state can ride in the chat platform's message metadata.
- **Mirror, do not summarize** external docs. A summary is cheaper to read and
  impossible to trust.
- **Humans merge curated knowledge.** Automation proposes, a person disposes.
- **Fail loudly.** A silently empty digest is worse than none.
- **Never a dry "not found".** Say where an answer came from; if the vault is
  empty, ask the agent that can look.
- **A model may tighten a safety check, never loosen it.**
- **Pin model versions.** Never a floating alias for a production job.

## Mapping to a cloud deployment

| Concern | Typical choice |
|---|---|
| Models | Managed model API (Bedrock Converse): two pinned tiers, an input cap, a budget alarm (`llm.py`) |
| Runtime | One serverless function routed by event type (`handler.py`) |
| Schedules | Managed scheduler firing the digest and the peak flows |
| Idempotency | Object-store conditional writes (`If-None-Match: *`) |
| Secrets and encryption | Parameter store for secrets; one key dedicated to the system (explicit-action policy, rotation, use only through its own roles) for environment, logs and buckets |
| Guard rails | Concurrency cap, no async retries, lifecycle rules, budget alarms |
| Deploy | CI with short-lived OIDC credentials, never stored keys |

## Layout

```
src/opsbrain/   the patterns above
tests/          unit tests, no network
examples/       demo.py
sample_vault/   tiny vault used by the demo
docs/           article draft and architecture diagram
```

## Not included on purpose

Real integrations, credentials, infrastructure code and any data from a real
environment. Plug your own sources into `collector.collect`, your sender into
`newspaper.publish`, your agent into `AgentClient`, and your search backend
into `BoundedLogTools`.

## Credits

The vault design, the structure that says where every file lives, who writes it
and how it is read, is by [Nano](https://github.com/aesouza98) ([site](https://aesouza98.github.io)).

## License

MIT, see [LICENSE](LICENSE).
