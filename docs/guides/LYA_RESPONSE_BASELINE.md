# Measure LYA’s response time

Run this check on the home laptop and the personal iPhone. Record the Git revision, whether the installation has local changes, the Python and iOS versions, and the selected hearing and chat provider names in your private notes. Keep provider settings and model choices consistent between comparison runs.

1. Use a stopwatch with a lap button on a separate device. Across both clients, use the same short public prompts, such as “Why does the Moon appear to change shape?” and “Explain the difference between a list and a tuple.” Use ordinary chat for this baseline.
2. For typed turns, start timing at submission. For spoken turns, start at your last word. Record elapsed milliseconds at the first visible transcript, first visible answer text, and first audible reply. Leave a field empty if the event is hidden or does not happen. Typed turns always leave the transcript field empty.
3. Record the first turn after restarting the tested process as `cold`. Label repeat turns without a restart `warm`. Capture at least three warm runs per device and input mode for an initial comparison. Collect at least 20 per group before using the reported 95th percentile. Record `retry` if LYA asks you to repeat or `error` if the turn fails. Leave timings empty in those rows so failed attempts stay visible in the counts.
4. Save a CSV outside the repository. Use the following header and structure. The numbers below are examples.

```csv
device,input,run,status,transcript_ms,text_ms,audio_ms
laptop,typed,warm,ok,,1250,
iphone,spoken,cold,ok,1350,2840,3200
iphone,spoken,warm,retry,,,
```

From the LYA folder, summarize the file with Python. Replace `55b6c30` with the installed revision. If the installation has local changes, append `+dirty` and identify the patch in your private notes.

```powershell
python tools/response_baseline.py C:\path\to\runs.csv --revision 55b6c30 --source live
```

The report groups results by device, input method, and cold or warm run. It counts failures and retries and includes the sample count for each measured event. It reports the median and, for at least 20 observations, the 95th percentile using the nearest-rank method. `null` means the group is too small for that statistic. Use `--source fixture` for simulated samples and save those in a separate file. Start a new file if the devices use different revisions or if you change the model or provider configuration.

The reported times are elapsed from submission or last word. They do not independently measure model generation, network delay, and speech synthesis. The phone service also reports those server stages where available through its existing `Server-Timing` header. Treat server timing and stopwatch observations as separate measurements. Record only timing numbers and the listed outcome codes in the CSV.
