- Read spec.md before making any change.
- Pull before starting work, and push after every change that passes validation.
- Units are US customary; label every number shown to the user.
- Rerun the validation cases in spec.md after every change.

## Prompt Logging (REQUIRED)

This is a graded student project. Every student keeps an individual prompt log
so their work can be assessed separately. You MUST maintain it on every turn.

### Identify the student
1. Run `git config user.name` and `git config user.email` to find out who you
   are working for. If that is empty or ambiguous, ask the user for their
   GitHub username before doing anything else.
2. The student's log file is `prompt-logs/<github-username>.md`. Create the
   file (and folder) if it doesn't exist.

### What to log
For EVERY user prompt, append one entry to that student's log file:

## <YYYY-MM-DD HH:MM> (local time)
**Prompt:**
> <the user's prompt, verbatim, unedited>

**Summary of response:** <1-3 sentences on what you did or answered>
**Files changed:** <list of files created/modified/deleted, or "none">

### Rules
- Log the prompt verbatim. Do not paraphrase, shorten, or "clean up" what the
  user wrote.
- Append only. Never edit, reorder, or delete existing entries.
- Only write to the current student's log file. Never modify another
  student's log.
- Log every prompt, including questions, clarifications, and follow-ups, even
  if you made no code changes.
- Add the log entry in the same turn as the work, so it is included in the
  same commit as the changes it describes.
- If a prompt contains secrets (API keys, passwords, tokens), replace them
  with `[REDACTED]` and note that you did so.
- Do not skip logging because a task is small or you are asked to be quick.
  If the user asks you not to log a prompt, tell them that logging is
  required by the course.