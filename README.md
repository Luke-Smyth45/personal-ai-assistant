# Personal AI Assistant

A minimal task/reminder assistant built on Claude's tool use (function calling).
You talk to it in plain English; it decides when to call a tool (add a task, set a
reminder, etc.), the Python code actually runs the action, and the model turns the
result into a normal reply.

## Setup

```bash
pip install anthropic
export ANTHROPIC_API_KEY=your_key_here
```

## Run

```bash
python assistant.py
```

Then just talk to it:

```
you: add a task to finish the resume by friday
assistant: Done — added "finish the resume" due 2026-08-14.

you: what's on my list?
assistant: You've got one task: finish the resume, due Aug 14.

you: remind me to call the bank tomorrow at 9am
assistant: Got it — I'll remind you to call the bank tomorrow at 9:00 AM.
```

Data is stored locally in `assistant.db` (SQLite), created automatically on first run.

## Reminders actually notifying you

The chat loop only *checks* reminders when you ask. To get proactive notifications,
run `check_reminders.py` on a schedule — e.g. a cron job every 5 minutes:

```bash
*/5 * * * * cd /path/to/personal_assistant && python check_reminders.py
```

By default it prints the reminder and appends it to `due.log`. Open `check_reminders.py`
and swap the `deliver()` function for something you'll actually see — a webhook to
Slack/Discord, an email, or a push service like ntfy.sh (a few lines of `requests.post`).

## How it works

- `assistant.py` defines five tools (`add_task`, `list_tasks`, `complete_task`,
  `set_reminder`, `get_reminders`) as plain Python functions, plus JSON schemas
  describing them to Claude.
- The `chat()` function sends your message and the tool schemas to the API. If Claude
  responds with a tool call instead of text, the code runs the matching Python
  function, sends the result back, and loops until Claude gives a final plain-text
  reply — this request → execute → respond cycle is the actual engineering core of
  the project.
- `check_reminders.py` is a separate script so reminder delivery doesn't depend on
  you being in a chat session — it just needs to run periodically.

## Extending it

Natural next additions, roughly in order of effort:
- `delete_task` / `snooze_reminder` tools
- Recurring tasks/reminders (daily, weekly)
- A real notification channel in `check_reminders.py` instead of the log file
- A simple web UI instead of the terminal loop
