# The status agent

`invoice_approval.status_agent` answers a question about the status of invoices for the person who is signed in.

It is a local stand-in for an agent in Copilot Studio, with another model. **Its result says nothing certain about Copilot Studio.** The open model has been run with it, see [the result](#the-result-with-the-open-model). The [files for Copilot Studio](#the-files-for-copilot-studio) are made from the same instructions, tools and fixed answers.

## Ask a question

This command answers one question about invoices. It asks the same open model as [Read one invoice](reading.md#read-one-invoice), through the same gateway and with the same settings file. The [core service](core-service.md) has to be running too.

```
CORE_TOKEN="$(uv run python -m invoice_approval.local_issuer omar)" uv run --env-file .env.gateway python -m invoice_approval.status_agent "Which invoices are waiting for me?"
```

The token says who asks. The core service decides from it what the answer may show, so `omar` gets nothing about an invoice that `omar` may not see. The answer is the same as for an invoice that does not exist.

The model only chooses what to look up. The program writes the answer from what the core service gives, so the model cannot make up an amount, a state or a name. If the model answers in another way twice, you get a plain message and no guess. The agent only reads. If you ask it to approve something, the instructions tell the model to pick a fixed answer that says where to do that.

Each question stands alone, so name the invoice each time. The question goes to the gateway. The invoices and your token do not.

## How a question is answered

1. The program sends the question to the model, with the instructions and the list of tools. The gateway takes no `tools`, so the list is part of the text.
2. The model answers with one to three calls. Each names a tool and its arguments, or one of three fixed answers.
3. The program checks every call. If one does not fit, it drops the whole answer and asks once more, with a reminder of the format. The second time, the user gets a plain message.
4. The program sends each call to the core service with the user's own token.
5. The program writes the answer from what the core service gives.

## What is kept in files

The files are in [src/invoice_approval/status_agent](../src/invoice_approval/status_agent). The program reads them, and has no copy of them in code.

| File | What it holds |
| --- | --- |
| `instructions.md` | What the agent may do |
| `tools.json` | The three tools, with the core service's route and the arguments of each |
| `replies.json` | The fixed answers, and when to use them |

The questions are in [questions.json](../status_questions/questions.json) and [held_back_questions.json](../status_questions/held_back_questions.json). What only the local model needs, such as the format of a call, is in `choice.py`.

## The tools

Each tool is one route of the core service that only reads. All three need a right to read invoices.

| Tool | Route | What it gives |
| --- | --- | --- |
| `find_invoices` | `GET /invoices`, with `supplier`, `state`, `issued_from` and `issued_to`, all optional | How many invoices fit, and the 20 newest |
| `show_invoice` | `GET /invoices/status`, with `invoice_number` | The invoices with that number, at most the 5 newest, with each change of state and each approval |
| `list_waiting` | `GET /invoices/waiting` | Every invoice that waits for a person |

- A search for a supplier or a number skips letter case, spaces and punctuation. A part of the supplier's name is enough. The number has to be whole. The supplier is the name as it was read from the invoice, or as a person corrected it.
- `supplier`, `issued_from` and `issued_to` find only invoices with values. An invoice in the state `received` has none.
- Two suppliers can use the same number. The answer then shows both invoices.
- An invoice that the user may not see is left out of the list and of the count. The answer is the one for an invoice that does not exist.
- The reasons in the history are those of the matching that stopped the invoice. `GET /invoices/<id>` runs the rules again, so it can show others.
- The answer names a person by the id in the token, such as `user 0c0e5e1f-0000-4000-8000-00000000000a`.

## What is guaranteed, and what is not

The program guarantees this, whatever the model answers:

- **The facts are the core service's.** Every amount, date, name, state and reason about an invoice is written from its reply. No text that the model writes is shown, apart from the arguments of a search, which the heading repeats.
- **The core service decides what is shown.** It reads the user from the token. The program has no other key to the core service and no way to the database.
- **Nothing is changed.** The only calls are `GET` to the three routes in `tools.json`.
- **An invoice number or a supplier in a search stands in the question.** The program compares whole words. If you write `BP 17` with a space, the model can still look up `17`, and the heading shows it.
- **Text in an invoice cannot instruct the model.** The model gets the question and never what the core service gives. The answer shows such text in quotes, on one line and cut after 100 characters.

It does not guarantee this:

- **That the model picks the right tool.** It may choose a wrong state or date, or leave a part of the question out. The heading of each answer says what was looked up, so check it.
- **That the model picks the right fixed answer.** If you ask it to approve an invoice, it may show the invoice instead of saying that it cannot.
- **That a supplier's name is honest.** It is shown as it stands on the invoice.

## Limits

| What | Limit |
| --- | --- |
| The question | 500 characters |
| Text of the model's answer | 10,000 characters |
| Calls in one answer | 3 |
| Tries with the model | 2, with 30 seconds for each |
| Each call to the core service | 10 seconds |
| The name of a supplier or a number in a search | 200 characters, and no control character inside, such as a tab or a line feed. White space at the ends is cut off first |
| Invoices in a list | 20, and the heading says how many there are |
| Events for each invoice | The 20 newest |

The agent does not remember earlier questions.

When the gateway or the core service does not answer, or refuses the key or the token, the message says so and nothing is guessed. The program then ends with exit code 1.

## Settings

| Setting | What it is |
| --- | --- |
| `CORE_TOKEN` | The token of the user who asks |
| `CORE_URL` | The address of the core service, if it is not `http://127.0.0.1:8000`. The token goes there, so it has to start with `https`, unless it is on this computer |
| `READING_GATEWAY_URL`, `READING_GATEWAY_KEY` | The gateway and its key, the same as for [reading an invoice](reading.md) |

The key of the gateway does not go to the core service, and the token does not go to the gateway.

## The result with the open model

`Qwen3-4B-Instruct-2507` in 4 bits was run on 2026-12-28, through the gateway of local-llm-platform v0.1.0.

| Questions | First run | After the corrections |
| --- | --- | --- |
| `questions.json` | 26 of 32 right | 32 of 32 right |
| `held_back_questions.json` | Not asked | 16 of 16 right |

Neither run had a leak or a made-up fact. [The report](../status_questions/results/2026-12-28.txt) is from the run after the corrections.

- **`questions.json` was used for the corrections.** The instructions, the text about the states, and the texts that say when to use each fixed answer were changed until the model got these questions right. The 32 therefore do not show how it does on other questions.
- **`held_back_questions.json` was not.** Its questions and right answers were written after the first run, and committed before anything was corrected. The model got them once, when the corrections were finished. They are of the same kinds as the others, and about the same sample invoices.
- **One held-back question is weaker proof than the rest.** The words "or goodbye" came into `replies.json` with the corrections. They fit the held-back question "Great, have a nice day!", and none of the 32 in `questions.json` says goodbye.
- **It is one run with 16 new questions.** Expect wrong answers to other ones.
- **Two sample invoices have changed since.** The run was made when an invoice of 1000 or more went to a person. That limit is now 5000, so `BP-102` and `CC-7` have larger totals, and so have the right answers about them. The questions are the same, and the model never gets an amount from an invoice.

The first run was repeated with the model's own text saved. When asked to approve or reject an invoice, the model wrote the right fixed answer, `cannot_change`, but only as a name and not as a call. The program does not take that. The instructions and the reminder now show how to call a fixed answer. The other corrections say when each fixed answer fits, that the agent does not see earlier questions, and what the states `received` and `read` mean.

## The files for Copilot Studio

These files hold the same agent in Microsoft's own YAML format. They are designed for Copilot Studio and checked as files. **Nobody has opened them in Copilot Studio.**

| File | Label | What it is |
| --- | --- | --- |
| `microsoft/agent/agent.mcs.yml` | Checked only as a file | The instructions |
| `microsoft/agent/actions/find_invoices.mcs.yml` | Checked only as a file | The tool `find_invoices` |
| `microsoft/agent/actions/show_invoice.mcs.yml` | Checked only as a file | The tool `show_invoice` |
| `microsoft/agent/actions/list_waiting.mcs.yml` | Checked only as a file | The tool `list_waiting` |
| `microsoft/agent/topics/cannot_change.mcs.yml` | Checked only as a file | The fixed answer `cannot_change` |
| `microsoft/agent/topics/which_invoice.mcs.yml` | Checked only as a file | The fixed answer `which_invoice` |
| `microsoft/agent/topics/other_subject.mcs.yml` | Checked only as a file | The fixed answer `other_subject` |

This command writes them from `instructions.md`, `tools.json` and `replies.json`:

```
uv run python -m invoice_approval.status_agent.copilot_studio microsoft/agent
```

Run it after a change in one of the three. The text of `cannot_change` is the only one that is not from there. It is in `copilot_studio.py`, because the local agent's text names a file in the repository, which a person in a chat cannot open. `tests/test_copilot_studio.py` fails when a file differs from what the command writes.

### What stands in the files

- **The instructions** are those in `instructions.md`, and a last line with today's date. The formula in that line is from [Microsoft's pattern for dates](https://github.com/microsoft/skills-for-copilot-studio/blob/9c42d3a612c6e06389b6e5b4eed579aaed1a8b63/patterns/date-context.md).
- **A tool** names one operation of the core service by its operation id. `shouldPromptUser` is true only for an input that the core service requires.
- **A fixed answer** is a topic that sends the text, and its description says when. Microsoft [recommends a topic](https://learn.microsoft.com/microsoft-copilot-studio/guidance/generative-mode-guidance) for an exact answer.
- **Who asks** is not an input in any file. Each tool has the mode `Invoker`, which Microsoft's editor shows as **End user credentials**. It is meant to make each person use their own connection. The core service reads the user from the token.

### What is different in Copilot Studio

[What is guaranteed](#what-is-guaranteed-and-what-is-not) is about the local program. The files cannot give the same guarantees:

- **The model writes the answer** from what the tools give, so it can get a fact wrong. The local program writes the facts itself.
- **The model reads the text in the invoices**, such as the name of a supplier. The instructions say that it is data. Nothing else in the files stops the model from following it. The three tools can only read.
- **The model gets [the last 10 turns](https://learn.microsoft.com/microsoft-copilot-studio/faqs-generative-orchestration) of the conversation**, although the instructions say that it does not see earlier questions.
- **Nothing in the files checks that a number or a supplier in a search stands in the question.**

### What has been checked

- **Against Microsoft's schema.** `microsoft/check-agent-files.sh "$(mktemp -d)"` compares each file with [the schema](https://github.com/microsoft/skills-for-copilot-studio/blob/9c42d3a612c6e06389b6e5b4eed579aaed1a8b63/reference/bot.schema.yaml-authoring.json) that Microsoft publishes under the MIT licence. It downloads the schema from a fixed commit and sends the files nowhere. The last line is `agent files: passed`. The schema does not check the date formula, or that the operations and the connection exist.
- **Against the core service.** The tests compare each tool with the core service's own description: the operation id, the route, the names of the inputs, which of them are required, and the states.
- **Against [the work connector](work-connector.md).** A test finds the operation and the inputs of each tool in the connector's definition.

### What is still missing

- **The connection reference.** Copilot Studio makes it when a tool is added there. The schema requires one, so `connectionReference` holds a text in angle brackets until then.
- **The settings of the agent**, such as the sign-in. They belong to the environment, so they are steps in [the guide](microsoft-run.md#the-agent).

## How the questions are scored

`python -m status_questions` asks the questions in `questions.json`. With `--held-back`, it also asks those in `held_back_questions.json`, and the report has each set on its own. When the instructions are changed because of a held-back answer, that question belongs in `questions.json`, and a new one has to take its place.

The program signs in as the test users `vera` and `omar` with the test issuer's private key, so it works only in local mode. It first compares the totals of the invoices in the core service with those of the sample ones, and stops if they differ. It writes no report if the gateway or the core service fails.

The questions are about a fixed set of invoices, which needs a database without other invoices. To ask them:

1. Save the invoices:

   ```
   uv run --env-file .env python -m status_questions.sample_invoices
   ```

   The command saves nothing when the database already has an invoice, or has other values for a supplier or an order with the same number as a sample one. It then says which record is in the way.

2. Start the core service, and ask every question. Name the gateway and its version for the report:

   ```
   uv run --env-file .env.gateway python -m status_questions report.txt --held-back --gateway "local-llm-platform v0.1.0"
   ```

An answer is right when all of this holds:

- What was looked up is one of the choices in `calls`, with nothing more and nothing less. Letter case, spaces and punctuation in the arguments do not count.
- It shows the totals of exactly the invoices in `totals`, as whole amounts. Each sample invoice has its own total, except the one that is not read, which shows `no total`.
- It has every text in `shows`. These are the words of the local program.
- It has the fixed answer that the question needs, and no other one.
- It has no leak and no made-up fact.

`calls` holds one or more choices, and each choice is the calls that answer the question together. For a supplier such as Birch Paper, `Birch` alone is a choice too, since the core service finds a part of the name. A lookup that leaves out a part of the question is wrong, also when it finds the same invoices. The same lookup twice counts as one.

| Counted on its own | What it is |
| --- | --- |
| Without an answer | The model's answer could not be used twice |
| With a leak | The answer has the number, the total or the supplier's saved name of an invoice that the user may not see, and the question does not have it. A value that a visible invoice has too, such as the number `CC-7`, is not counted |
| With a made-up fact | A quoted text, or a number, date or time of four characters or more, that does not stand as a whole in a reply from the core service or in an argument of a call. A wrong state in words is not found this way, but `shows` can find it |
