"""
Checks for reminders that are due and delivers them.

Run this on a schedule so reminders actually surface without you asking —
e.g. a cron job every 5 minutes:

    */5 * * * * cd /path/to/personal_assistant && python check_reminders.py

The default "delivery" is just printing + a line appended to due.log, since that
works anywhere with zero setup. Swap deliver() below for something you'll actually
see (a Slack/Discord webhook, an email, a push notification, an ntfy.sh topic, etc).
"""

from datetime import datetime

from assistant import get_db


def deliver(reminder):
    message = f"REMINDER: {reminder['text']} (was due {reminder['remind_at']})"
    print(message)
    with open("due.log", "a") as f:
        f.write(f"{datetime.now().isoformat()} - {message}\n")

    # --- swap in a real notification here, e.g.: ---
    # import requests
    # requests.post("https://ntfy.sh/your-topic-name", data=message.encode())


def check_due_reminders():
    now = datetime.now().isoformat()
    conn = get_db()
    due = conn.execute(
        "SELECT * FROM reminders WHERE delivered = 0 AND remind_at <= ?", (now,)
    ).fetchall()

    for row in due:
        reminder = dict(row)
        deliver(reminder)
        conn.execute("UPDATE reminders SET delivered = 1 WHERE id = ?", (reminder["id"],))

    conn.commit()
    conn.close()
    return len(due)


if __name__ == "__main__":
    count = check_due_reminders()
    print(f"Checked reminders — {count} delivered.")
