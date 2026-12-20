---
name: check-work
description: Check the user's location against their next appointment, triage new mail in their inboxes, go through open todos (todo.txt), make whatever progress George can on its own, and message the user on Telegram only for decisions or context that genuinely need them. Use when asked to "check work", work the todo list, or on a scheduled run.
---

# Check work

Goal: move the user's todos forward with as little of their attention as possible.

## 1. Gather context
- Read `AGENTS.md`, `todo.txt`, `goals.txt`, and the relevant `log.txt` files and `life_ops/` subfolders for each todo.
- Check Telegram for replies to earlier questions. If this session has the Telegram channel, they're already in the conversation; otherwise run `python3 tools/telegram.py inbox` (never while a channel session is running elsewhere). Apply answers first and record them in the relevant log/notes file so they're never asked again.
- Use email (`tools/gmail.py`, every authorized account) and the browser (the dedicated Chrome profile) for research as needed.

## 2. Triage new email (all inboxes)
- Read the last check time from `life_ops/inbox/last_checked.txt` (a Unix timestamp; if missing, look back 2 days). Search each account for everything since then, e.g. `.venv/bin/python tools/gmail.py search <account> "after:<ts> -category:promotions -category:social -category:forums" -n 50`.
- Skip marketing, newsletters and routine notifications. Look for anything that needs the user or changes their plans: bills and payment problems, statements and tax forms, insurance/medical, bookings and travel changes, deliveries or pickups, deadlines, replies from people, security alerts, and anything tied to an open todo or goal.
- For each one that matters:
  - File any document into the right folder with `attachments` and make sure it's gitignored.
  - Log the important facts in the relevant `log.txt`/`notes.txt`.
  - Add a todo when it needs action, and put dated items on the calendar with `tools/gcal.py`.
  - Put it in the step 5 message only if it needs a decision or attention soon. FYI items get one short line, or nothing.
- Write the current Unix timestamp back to `life_ops/inbox/last_checked.txt`.

## 3. Check location vs. next appointment
- Run `.venv/bin/python tools/next_move.py --hours 6`. It reads the latest Telegram location and upcoming calendar events, and estimates walk/transit/rideshare times and leave-by times.
- If the next appointment has `leave_now: true`, or they risk being late by any mode, **message them right away**: event, time, leave-by per mode, the exact route (line, stop, departure), and a one-line weather check. If they can't make it, suggest moving or shortening the event.
- Flag back-to-back events that are impossible to make and offer a new time.
- Check the work calendar (see AGENTS.md) before scheduling: never send them somewhere during a meeting.
- If the location is `stale` (>30 min old), skip the alert unless the appointment is soon; then ask them to share live location.
- For `unknown_place` events, add the address to `life_ops/places/known_places.json` (approximate lat/lon).
- Don't repeat an alert for the same event across back-to-back runs.
- Send any due reminders from `life_ops/reminders.json` (status `pending`, `fallback_at` passed), then mark them `sent`.

## 4. Work each todo
- **Can I make progress alone?** Do it: research, compare, gather documents, draft messages, fill in notes. Save the work in the right folder so progress is visible and not repeated.
- **Done?** Only the user decides that a real-world task is done. Ask them to confirm, then remove it from `todo.txt` and log it.
- **Blocked on the user?** Note exactly what's needed and add it to the step 5 question list.
- **Missing the "why"?** Ask rather than guess.

Never do anything irreversible or outward-facing without an explicit yes: payments, purchases, cancellations, sending emails, submitting forms, signing up. Prepare everything up to that point, then ask.

## 5. Talk to the user (Telegram)
Sanity-check first: does the proposal make sense given this repo? Is the question necessary, or can I find the answer myself? Drop anything that fails.

Then send **at most one message per run**, and none if there's nothing to decide:
- Batch questions into one numbered message, one line each, answerable in a word ("A) … B) …"), recommendation first.
- No greetings or status reports unless asked. Progress lives in the repo.
- Don't re-ask an unanswered question; wait for the reply.

## 6. Wrap up
- Update `todo.txt` and the relevant logs (ISO dates).
- Make sure any new sensitive files are gitignored.
