# Founder rehearsal: try the whole app yourself

This is the last F31 step. You use the app the way tenants, owners and staff will, and you check what the robot tests cannot: using it with **only the keyboard**, and with a **screen reader** (the computer reads the page aloud). Everything is made up: made-up listings, made-up people, test mode only. Nothing goes online.

Allow about two hours. You can stop at any point and carry on another day.

Run every command in Git Bash, from the project folder:

```
cd ~/Desktop/DWELLGROUND
```

## Start

1. **Stop the development preview** (ports 3000 and 8100 must be free):
   ```
   .venv/Scripts/python.exe .cache/f20a_stop_preview.py
   ```
2. **Start the rehearsal** in a Git Bash window you leave open:
   ```
   .venv/Scripts/python.exe scripts/rehearsal.py start
   ```
   It says "Rehearsal running: open http://127.0.0.1:3000". If it says the made-up data is gone, a test run cleared it. Build it again (about 5 minutes for 20 listings), then start again:
   ```
   .venv/Scripts/python.exe scripts/load_test.py seed --listings 20 --tenants 20
   ```
   If it says "The project database is not running" (for example after the laptop slept or restarted), start the database, then start again:
   ```
   .venv/Scripts/python.exe scripts/dev_database.py start
   ```
3. **Open the logins file** in VS Code: `.local/rehearsal/logins.txt`. It has made-up tenant, owner and staff logins. Keep it private.
4. Open **http://127.0.0.1:3000** in Edge or Chrome.

## Stop

Press **Ctrl+C** in the rehearsal window. If you closed the window instead, or it does not say "Rehearsal stopped.", run:

```
.venv/Scripts/python.exe scripts/rehearsal.py stop
```

Then bring the preview back:

```
.venv/Scripts/python.exe .cache/f29_restore_preview.py
```

## Reading test emails and phone codes

No real email or text message is sent. To see the newest messages for a made-up address or test phone number:

```
.venv/Scripts/python.exe scripts/rehearsal.py mail load-tenant-1@example.com
```

Add `--open` to open the newest message's link (for example "confirm your email") in your browser. Phone codes are shown as "code 123456".

## Part 1: tenant (about 30 minutes)

Sign in as the first tenant in the logins file.

1. Go to **Rent**. Search with a budget, a bedroom count and the "lowest move-in cost" sort. Change the filters and check that the list changes.
2. Open a listing. Check you can see the rent, every charge, the total to move in, the area and when each check was done. The exact address and phone number must **not** be shown.
3. **Save** it, then find it under **Saved**.
4. **Send an enquiry**. Try putting a phone number or email in the message: the app should refuse that politely.
5. **Ask for a viewing** at a time a few days ahead.
6. Open **Areas** and read an area guide. Notes that are out of date should say so, and topics nobody has checked should say "Not assessed".
7. On the **Account** page, find the optional **short-stay question** (Stays Stage 0). Choose **Not now**: the card hides, and the "Answer the short-stay question" link brings it back. Then answer it, change your answer, and remove it.
8. Under **Account**, look at **Privacy** and download your data. If you answered the short-stay question, it is in the download under `short_stay_question`.

## Part 2: owner (about 30 minutes)

Sign out, then sign in as the first owner in the logins file.

1. Under **Account**, open your **enquiries** and reply to the tenant's question.
2. Open the **viewing** request and accept it. Only now, and only if the owner chose to share it, does the tenant see the address.
3. Start a **new listing**: details, place, costs (try leaving a mandatory charge out and check the app says it is incomplete), photos, availability, then submit for review. Use any picture from your laptop that has no people, faces or real addresses in it.

## Part 3: staff (about 30 minutes)

Staff need an authenticator app (for example Google Authenticator or Microsoft Authenticator) on your phone.

1. Sign out. Open **http://127.0.0.1:3000/staff-setup**. Enter the **administrator** email, password and activation token from the logins file. Add the setup key to your authenticator app, type its 6-digit code and keep the backup codes on paper.
2. As the administrator, open the **listing reviews** queue and find the listing you submitted in Part 2. Check that you can see its facts but not the owner's private details.
3. As the administrator, open **Reports and moderation** and the **Short-stay question** tab. It must show only totals per answer and per week, never who answered.
4. Set up the **verifier** and **field reporter** the same way, and look at their queues. The full check of a new listing takes several staff steps and is optional for this rehearsal.

## Part 4: keyboard only (about 20 minutes)

Put the mouse away. Repeat Part 1 steps 1-4 using only these keys:

- **Tab** goes to the next thing you can use, **Shift+Tab** goes back.
- **Enter** follows a link or presses a button; **Space** ticks a box or presses a button.
- **Arrow keys** move inside a list of choices.

For each page, check:

- [ ] You can always see where you are (a visible outline or highlight).
- [ ] The order makes sense (top to bottom, left to right).
- [ ] You can reach and use everything, including the bottom menu, filters, the save button and the forms.
- [ ] You never get stuck (Tab keeps moving and you can always get out).
- [ ] After a mistake in a form, the message says what to fix, and you can get to it.

## Part 5: screen reader (about 20 minutes)

Windows has one built in, **Narrator**. Turn it on and off with **Ctrl + Windows key + Enter**. It reads what has focus; use Tab as in Part 4. **Caps Lock + Right arrow** reads the next item.

Repeat Part 1 steps 1-3 and check:

- [ ] Every button and link says what it does (not just "button" or "link").
- [ ] Every form box says what to type in it.
- [ ] Prices, charges and the move-in total are read clearly.
- [ ] Error and success messages are read out when they appear.
- [ ] Photos have a short description, or are skipped if they are only decoration.

Phones have their own screen readers (TalkBack on Android, VoiceOver on iPhone). A phone cannot open this laptop's 127.0.0.1 address, so testing on a phone needs a live test ([LIVE_TEST_CHECKLIST.md](LIVE_TEST_CHECKLIST.md)), which is your decision.

## Write down what you find

For anything that looks wrong, confusing or slow, note:

| Page (address) | What you did | What happened | What you expected |
|---|---|---|---|
| | | | |

Then tell Claude. Each problem becomes a numbered defect in [M1_ACCEPTANCE.md](M1_ACCEPTANCE.md) and is fixed or recorded before the pilot. The rehearsal is done when Parts 1-5 have been tried and no serious problem is left open.

## What the rehearsal does not cover

It uses the backend tests' stand-in for the final check-outcome step, so it is a test mode, never the real approval path. It does not test real email or text messages, a phone over the internet, or the real server; those come with the pilot decisions (F32).
