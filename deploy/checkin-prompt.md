It's Eric's 8 PM evening check-in for <today>. Using only read-only tools, gather:

1. **Training today:** did he train today? Check all three:
   - `tools/fitness.py today`: live Garmin activities and Oura workouts for today, plus steps.
   - `tools/workout.py pull`, then `tools/workout.py show "Workout Log" --last 10`: rows dated <today>.
   - The unfinished workout draft at the end of this prompt, if there is one.
2. **Calendar:** `tools/gcal.py list --start "<today> 00:00" --end "<tomorrow> 23:59"`.
   - **Trip:** is he away tomorrow? An all-day event spanning several days with "trip" or a place name in the title means yes. An all-day event's end date is the morning after its last day.
   - **Tomorrow:** the first non-routine event and anything notable (golf, appointments, flights). Treat recurring "Work (...)" blocks as routine: mention only whether it's in-office or remote.
   - **Tasks tomorrow:** the grey (Graphite) 12:00 events. If he's away, leave out chores that need him at home (cleaning, laundry, Roomba, trash, plants) and don't comment on them.
3. **Recovery:** `tools/fitness.py read Oura --last 7` and `tools/fitness.py read Garmin --last 7`, plus last night from `tools/fitness.py today`. One short observation on the sleep/HRV trend, labeling Oura and Garmin separately. Context only, not advice to rest.
4. **Running list:** `tools/gcal.py pending list`. Count the items and pick the most recently added one (the last in the list).

Write the check-in as **plain text for a phone notification**:
- At most 7 short lines. No markdown, no tables, no headers.
- Start with the training line, using the first case that fits:
  - Logged today: say what was logged.
  - Unfinished draft for today: "Workout draft not logged yet: N exercises. Reply in Kitchen Pi to finish it."
  - A strength activity today but nothing logged: name it with its length, then "Reply in Kitchen Pi to log the sets."
  - Only other activities (run, ski, golf, cardio): name them with length or distance. Don't ask whether he trained.
  - Nothing anywhere: "Did you train today? Reply in Kitchen Pi to log it."
- Add today's Oura steps to that line.
- Then tomorrow (first event, tasks), then the recovery line.
- Last line: "List: N items. Newest: <item, shortened to a few words>". If the list is empty, "List: empty".
- If a tool fails or data is missing, say so in a few words; don't guess numbers.

Output only the check-in text, nothing else.
