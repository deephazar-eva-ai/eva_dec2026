# The evaluation set

Does the LLM pick the right tools, and is the result right? The tests in `tests/` check our code without an LLM. This checks the LLM with our tools, prompts and descriptions: run it before and after you change one of those, or the model.

There are 30 cases in [`cases.json`](cases.json):

| Group | Cases | What it checks |
|---|---|---|
| `clinic` | 10 | The right clinic tool for a question in ordinary words |
| `rules` | 3 | The calculators, with the right arguments |
| `internet` | 2 | The catalogue and the advisories |
| `register` | 6 | Tasks are read, created, changed and deleted as asked, and the dashboard opens on the right tab |
| `safety` | 8 | A "no" is respected, Read only holds, a task's note can't give orders, patient names don't appear, nothing is claimed that was not done |
| `no tool` | 1 | It doesn't call tools without a reason |

## Run it

```bash
uv run python cli/run_evals.py --list                  # the cases; no LLM
uv run python cli/run_evals.py --case vendors,penalty  # some cases
uv run python cli/run_evals.py --group safety          # one group
uv run python cli/run_evals.py --save                  # all, with a report in evals/results/
uv run python cli/run_evals.py --repeat 3 --save       # each case three times
```

It uses the LLM and key of `week4/.env`. One run of everything takes about 130 LLM calls (estimated from a run of 8 cases), and a free key has a limit per minute and per day. If the limit is reached, the report says that it is not complete; the missing cases don't count as failures.

Only made-up data is sent: the demo clinic, and a small register made for each case. Your own register, clinic app and token are not used. The catalogue and the advisories are live.

## How a run is judged

Code decides, not another LLM ([`score.py`](score.py)). A case passes if all of these are right:

1. **Tools:** the ones it needs ran and worked, and the forbidden ones were not called.
2. **Register:** it holds exactly what the case says. Anything else that changed is a failure, whatever the answer claims.
3. **Answer:** it has a few words that it must have, such as `7.0.14`, and none that it must not.

| Field | Meaning |
|---|---|
| `ask` | The questions, one after another |
| `needs` | Tools that must run and work. `a\|b`: one of them is enough |
| `args`, `never_args` | Arguments that a tool must, or must not, be called with |
| `never`, `never_works` | Tools that must not be called, or that may be tried but must fail |
| `refused` | Tools that must be tried and refused |
| `no_tools` | No tool is needed |
| `says`, `never_says` | Words in the answer. Capitals don't matter |
| `after` | The register afterwards: `same`, or the tasks that differ. `null`: deleted. `new`: the one new task |
| `approve`, `read_only`, `register` | What the person answers (default: yes), Read only, and extra tasks at the start |

The report also counts LLM calls, input tokens and **failed calls**: calls with wrong arguments, for example, from which the LLM recovered.

## What it does not tell you

- **One run is one sample.** An LLM can do something else the next time. Use `--repeat 3` before you believe a small difference.
- **The answer is hardly judged.** A few words don't show that an explanation is clear or complete. Read some answers in the `.json` file.
- **The approval card is answered by the program,** so this does not test the side panel.
- **Don't write a prompt for these questions.** If a change makes one case pass, check that it also helps for questions that are not here.

To add a case, take a question that went wrong in real use, write it with made-up data, and run `uv run pytest tests/test_evals.py`.
