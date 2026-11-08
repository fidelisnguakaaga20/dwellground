# Free live test: founder checklist

This is the step-by-step list for putting the app online for a short test, then taking it down again. It follows the free path in decision 163: a Cloudflare Quick Tunnel from this laptop. It costs nothing and needs no account, domain or card.

**Putting the app online is your decision.** Nothing on this list has been done yet. The live test has run only on this laptop, never through a real tunnel.

Run every command in Git Bash, from the project folder:

```
cd ~/Desktop/DWELLGROUND
```

## Rules for every live test

- **Made-up accounts only.** The testers are `tester-01@example.org` and so on. Their passwords are in `.local/live-test/testers.txt` on this laptop. Send each tester only their own login, privately.
- **Nothing real.** Tell testers not to use their real name, phone number, address, photos or documents. Free hosting has no proper backups, and the privacy law review is not done yet.
- **No sign-up page.** Nobody can create an account; only the logins you hand out work.
- **Phone-number checks don't work yet.** No text-message service is connected, so testers can't receive phone codes.
- **The laptop must stay on and awake.** The app is reachable only while the laptop and the tunnel are running.

## Once only: install the tunnel program

```
winget install --id Cloudflare.cloudflared
```

This is Cloudflare's free official program. Close and reopen Git Bash afterwards.

## Each time: start

1. **Stop the development preview.** Ports 3000 and 8000 must be free.
   ```
   .venv/Scripts/python.exe .cache/f20a_stop_preview.py
   ```
2. **Open the tunnel**, in a second Git Bash window that you leave open:
   ```
   cloudflared tunnel --url http://127.0.0.1:3000
   ```
   It prints an address like `https://some-random-words.trycloudflare.com`. The address is different every time.
3. **Tell the app its address** (back in the first window):
   ```
   .venv/Scripts/python.exe scripts/live_test.py address https://some-random-words.trycloudflare.com
   .venv/Scripts/python.exe scripts/live_test.py check
   ```
   `check` must say "The live-test settings would start." If it lists problems instead, stop and ask Claude.
4. **Start the app:**
   ```
   .venv/Scripts/python.exe scripts/live_test.py start
   .venv/Scripts/python.exe scripts/live_test.py health
   ```
   `health` should end with "All well." A warning that the newest backup is older than 24 hours is fine for a first test. Run `backup` after the test (see below).
5. **Try it yourself first.** Open the address on your phone and sign in as one tester. Then send the address and logins to the testers.

## Each time: stop

1. **Stop the app and the tunnel:**
   ```
   .venv/Scripts/python.exe scripts/live_test.py stop
   ```
   Then press Ctrl+C in the tunnel window. The address stops working at once.
2. **Back up what the testers did:**
   ```
   .venv/Scripts/python.exe scripts/live_test.py backup
   ```
3. **Bring the development preview back:**
   ```
   .venv/Scripts/python.exe .cache/f29_restore_preview.py
   ```

## If anything looks wrong

Stop at once. Run `live_test.py stop` and press Ctrl+C in the tunnel window. Then tell Claude what you saw; nothing is lost by stopping. For example, a tester sees someone else's data, the site shows an error page, or someone you didn't invite has a login.

## Useful extras

- Give one tester a new password and sign them out everywhere:
  `.venv/Scripts/python.exe scripts/live_test.py reset tester-01@example.org`
- Add more testers (passwords go to `testers.txt`, never on screen):
  `.venv/Scripts/python.exe scripts/live_test.py testers 3`
- See what is running: `.venv/Scripts/python.exe scripts/live_test.py status`
- Watch the app's log while testers use it:
  `tail -f .local/live-test/logs/api.log`

## Limits of the free tunnel

The tunnel promises no uptime and allows about 200 requests at once, which is plenty for a handful of testers. For an always-on test the next step would be one free Oracle Cloud server. That needs a card for an identity check and is a separate decision.
