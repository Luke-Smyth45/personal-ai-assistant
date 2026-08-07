"""
Personal AI Assistant — task & reminder manager with Claude tool use.

Setup:
    pip install anthropic
    export ANTHROPIC_API_KEY=your_key_here

Run:
    python assistant.py
"""

import json
import os
import sqlite3
from datetime import datetime

from anthropic import Anthropic

DB_PATH = "assistant.db"
MODEL = "claude-haiku-4-5-20251001"


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            due_date TEXT,
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            remind_at TEXT NOT NULL,
            delivered INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Tool implementations — one function per tool the model can call
# ---------------------------------------------------------------------------

def add_task(name, due_date=None):
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO tasks (name, due_date, created_at) VALUES (?, ?, ?)",
        (name, due_date, datetime.now().isoformat()),
    )
    conn.commit()
    task_id = cur.lastrowid
    conn.close()
    return {"status": "created", "task_id": task_id, "name": name, "due_date": due_date}


def list_tasks(include_completed=False):
    conn = get_db()
    if include_completed:
        rows = conn.execute("SELECT * FROM tasks ORDER BY due_date IS NULL, due_date").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE completed = 0 ORDER BY due_date IS NULL, due_date"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def complete_task(task_id):
    conn = get_db()
    cur = conn.execute("UPDATE tasks SET completed = 1 WHERE id = ?", (task_id,))
    conn.commit()
    found = cur.rowcount > 0
    conn.close()
    return {"status": "completed" if found else "not_found", "task_id": task_id}


def set_reminder(text, remind_at):
    """remind_at must be an ISO datetime string, e.g. 2026-08-08T09:00:00"""
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO reminders (text, remind_at, created_at) VALUES (?, ?, ?)",
        (text, remind_at, datetime.now().isoformat()),
    )
    conn.commit()
    reminder_id = cur.lastrowid
    conn.close()
    return {"status": "created", "reminder_id": reminder_id, "text": text, "remind_at": remind_at}


def get_reminders(include_delivered=False):
    conn = get_db()
    if include_delivered:
        rows = conn.execute("SELECT * FROM reminders ORDER BY remind_at").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE delivered = 0 ORDER BY remind_at"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# Map tool name -> python function, so the loop below can dispatch generically
TOOL_FUNCTIONS = {
    "add_task": add_task,
    "list_tasks": list_tasks,
    "complete_task": complete_task,
    "set_reminder": set_reminder,
    "get_reminders": get_reminders,
}

# Tool schemas the model sees — names/descriptions here are what it uses to decide when to call each one
TOOLS = [
    {
        "name": "add_task",
        "description": "Add a new task to the user's to-do list.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short description of the task."},
                "due_date": {
                    "type": "string",
                    "description": "Due date in YYYY-MM-DD format. Omit if no due date was given.",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "list_tasks",
        "description": "List the user's tasks.",
        "input_schema": {
            "type": "object",
            "properties": {
                "include_completed": {
                    "type": "boolean",
                    "description": "Whether to include already-completed tasks. Default false.",
                }
            },
        },
    },
    {
        "name": "complete_task",
        "description": "Mark a task as completed by its id.",
        "input_schema": {
            "type": "object",
            "properties": {"task_id": {"type": "integer", "description": "The task's id."}},
            "required": ["task_id"],
        },
    },
    {
        "name": "set_reminder",
        "description": "Set a reminder for a specific date and time.",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "What to be reminded about."},
                "remind_at": {
                    "type": "string",
                    "description": "ISO datetime to remind at, e.g. 2026-08-08T09:00:00. "
                                   "Resolve relative times like 'tomorrow at 9am' into this format "
                                   "yourself using today's date.",
                },
            },
            "required": ["text", "remind_at"],
        },
    },
    {
        "name": "get_reminders",
        "description": "List the user's reminders.",
        "input_schema": {
            "type": "object",
            "properties": {
                "include_delivered": {
                    "type": "boolean",
                    "description": "Whether to include already-delivered reminders. Default false.",
                }
            },
        },
    },
]

SYSTEM_PROMPT = """You are a personal assistant that manages the user's tasks and reminders.

Rules:
- Use the provided tools to add/list/complete tasks and set/list reminders. Don't just describe
  what you would do — actually call the tool.
- When the user gives a relative date/time ("tomorrow", "next Friday at 9am"), resolve it into an
  absolute date before calling a tool. Today's date is {today}.
- Keep responses short and conversational. After a tool call completes, confirm what happened in
  plain language rather than restating raw data.
- If a request is ambiguous (e.g. no clear due date), ask a brief clarifying question instead of
  guessing.
"""


# ---------------------------------------------------------------------------
# Function-calling loop
# ---------------------------------------------------------------------------

def run_tool(name, tool_input):
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return {"error": f"unknown tool '{name}'"}
    try:
        return func(**tool_input)
    except Exception as exc:  # keep the assistant alive even if a tool call fails
        return {"error": str(exc)}


def chat(client, history):
    """Send the conversation to Claude, executing any tool calls until we get a final text reply."""
    system = SYSTEM_PROMPT.format(today=datetime.now().strftime("%Y-%m-%d"))

    while True:
        response = client.messages.create(
            model=MODEL,
            max_tokens=1024,
            system=system,
            tools=TOOLS,
            messages=history,
        )

        # Collect the assistant's turn (may contain text and/or tool_use blocks)
        history.append({"role": "assistant", "content": response.content})

        tool_uses = [block for block in response.content if block.type == "tool_use"]

        if not tool_uses:
            # No tool calls — this is the final reply, return the text to show the user
            text_parts = [block.text for block in response.content if block.type == "text"]
            return "\n".join(text_parts)

        # Execute every requested tool call and feed the results back
        tool_results = []
        for block in tool_uses:
            result = run_tool(block.name, block.input)
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": json.dumps(result),
            })

        history.append({"role": "user", "content": tool_results})
        # loop again so the model can respond to the tool results (or call another tool)


def main():
    init_db()
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise SystemExit("Set ANTHROPIC_API_KEY before running (export ANTHROPIC_API_KEY=...)")

    client = Anthropic(api_key=api_key)
    history = []

    print("Personal assistant ready. Type 'quit' to exit.\n")
    while True:
        user_input = input("you: ").strip()
        if user_input.lower() in ("quit", "exit"):
            break
        history.append({"role": "user", "content": user_input})
        reply = chat(client, history)
        print(f"assistant: {reply}\n")


if __name__ == "__main__":
    main()
