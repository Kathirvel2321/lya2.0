# Reminders that ring on the iPhone

The [iPhone app](../../native/ios/README.md) has a second page, **Reminders**. iPhone itself rings them, so LYA can be closed and the laptop can be off. The laptop screen page is unchanged.

## Use it

| Do this | What happens |
| --- | --- |
| Type or dictate "remind me tomorrow at 6 PM to call the bank" | LYA shows the day and time before you tap **Add** |
| "Buy milk tomorrow at 6 PM" | Works too. Everything in this box is a reminder |
| Leave the time out | LYA asks you to choose it |
| "Remind me every Monday at 9 AM to send the report" | Repeats. Every day, weekdays, weekends, monthly and yearly work too |
| "Remind me privately at 9 to see the doctor" | The lock screen says only "Private reminder" |
| When it rings, press and hold | Choose **Done** or **Snooze 10 minutes** |
| Tap a reminder in the list | Change it. Swipe left to delete it |

The first time you tap **Add**, iPhone asks to allow notifications. Choose **Allow**, or nothing can ring.

## What to know

- **It rings like a message, not like an alarm clock.** It makes one short sound. In silent mode or Focus you may miss it, so don't rely on it to wake you or for medicine.
- **These reminders are separate from the laptop's.** The two lists do not copy each other yet.
- **The list stays on this iPhone** in one file inside LYA's private storage. It is left out of iCloud backups, so deleting the app or changing phones loses it.
- With a free Apple Account the app stops opening after 7 days until AltStore renews it. Whether alerts that are already set still ring then is not tested.
- Passwords, PINs, keys and card numbers are refused. The check uses patterns, so it can miss an unusual one.
- LYA can keep about 60 alerts, because iPhone allows 64 for each app. "Monday to Friday" uses 5, and a monthly reminder after the 28th uses 12.
- "Every 2 hours", "every Tuesday and Friday" and "when I get home" are not supported. LYA asks for a time instead.

## Results

The [cloud test](https://github.com/Kathirvel2321/lya2.0/actions/runs/51535982230) used the app like a person on a virtual iPhone 11 with iOS 26.5. Its pictures are under **Artifacts → virtual-iphone-pictures**.

| [Checked on the virtual iPhone](../../native/ios/Tests/Phone/ReminderCheck.swift) | Result |
| --- | --- |
| Rings while LYA is in the background, and Done removes it | Passed |
| Rings while LYA is closed, and Snooze moves it 10 minutes later | Passed |
| A private reminder rings without its words | Passed |
| Reminders are still there after closing LYA | Passed |
| LYA asks for a missing time and refuses a PIN | Passed |

| Sentences | Read correctly |
| --- | --- |
| [30 new sentences](phone.txt), first scoring | 29. The miss was fixed. The file now also holds 14 sentences added with fixes, and all are right |
| The laptop's [two](../2026-12-24-reminders/final.txt) [sets](../2026-12-24-reminders/final-2.txt), 60 sentences | 59. LYA asks for the time of "every Tuesday and Friday" |
| About 8,000 generated sentences at each of four different dates | Same answer as the fixed laptop, apart from the cases below |

The iPhone asks for the time in 5 of those 8,000 sentences where the laptop picks one, such as "remind me on Wednesday" said on a Wednesday afternoon. It accepts 29 February 2028, which the laptop asks about. No other time differs.

**Not tested:** a real iPhone, iOS 27, sound and vibration, silent mode, dictation, and alerts after the 7 days end.

## Fixed after the first version

"Remind me tonight to read chapter 5" was read as "today at 5 PM: read chapter". After "tonight", "tomorrow night" or "every evening", a number at the end of the words became the time. Now it is 9 PM and keeps the 5. The [laptop](../2026-12-24-reminders/README.md#how-times-are-read) had the same fault and got the same fix. App files built before this fix still have it.

Two test runs of the fix failed because GitHub's virtual iPhone was very slow. In one, the message was on screen but the check gave up first. In the other, a long press counted as a tap. The test now waits longer and repeats such a press. The app needed no change for this.
