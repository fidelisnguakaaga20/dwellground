# Android/iPhone installation and local test email

Authorized by the founder on 27 October 2026, including a request to support both phone platforms with friendly instructions. This is a scoped enhancement after F11, not authorization for publication, production infrastructure, real email or later marketplace features.

SRS section 32 originally allowed PWA installation in M2. The founder's explicit request prioritizes this installation capability earlier; offline public guides and other M2 modules remain unbuilt. The SRS baseline itself is unchanged.

## Local email

Only registered eligible ordinary accounts at `example.com`, `example.net` or `example.org` receive filesystem messages. Gmail and other real addresses receive nothing. The generic API acknowledgement deliberately does not confirm account existence or delivery. This request does not connect an email provider or manually verify any account.

`/test-email-help` explains the local procedure. From the workspace terminal run:

```powershell
.\.venv\Scripts\python.exe scripts/open_test_mail.py
```

Enter the synthetic account email. For recovery add `--purpose reset`. The helper verifies the guarded local development DB, restricts inspection to ignored workspace storage, bounds file counts/bytes, validates the recipient/purpose/date and exact loopback fragment link, and opens the newest matching message without printing the bearer token. The browser/server still checks expiration, consumption and account eligibility; opening the link never marks an account verified. No inbox/token HTTP API exists. Files may also be inspected manually under `.local/mail` by the local operator; do not share those bearer files.

## Installation

`/install` is linked from the home/account shells. A same-origin manifest declares standalone mode and code-drawn 192/512 icons; an Apple 180 icon and metadata support iPhone. Android uses the browser-provided prompt when available or its install menu. iPhone instructions use Safari → Share → Add to Home Screen. Install prompts are retained only in page memory; no install permission or native-device installation is inferred from a test event.

The service worker makes only same-origin GET navigation requests through the network with no-store. Failed navigation produces a generic 503 offline screen. APIs, photos, scripts and all mutations pass through; no CacheStorage, IndexedDB, background sync, notification/push permission, private-response caching, token storage or offline mutation queue is added. Service-worker script delivery is no-store with explicit type/scope. Existing backend session, CSRF, role and ownership rules remain authoritative.

## Reaching the app from a phone

The current server remains loopback-only on the laptop. A phone's `127.0.0.1`/`localhost` points to that phone. For ordinary use on both platforms, provide an accessible trusted HTTPS origin and matching secure backend configuration. Installation alone does not provide hosting, keep a laptop awake or make a laptop address reachable. An HTTPS preview/provider/deployment requires a separate authorized scope; no tunnel, LAN binding, insecure-cookie relaxation, certificate/trust changes, public deployment or account purchase is performed here.

For an Android-only developer test, Chrome's USB port forwarding can map phone port `3000` to laptop `127.0.0.1:3000`. Enable USB debugging on the phone, connect/approve the laptop, open laptop Chrome `chrome://inspect/#devices`, enable USB discovery and port forwarding, add device port `3000` → `127.0.0.1:3000`, then open phone Chrome `http://127.0.0.1:3000`. The laptop and cable must remain connected. This is a developer test path; no connected physical phone is assumed or claimed tested. There is no equivalent ready-to-use Windows/iPhone localhost setup in this batch.

Official references: [Next.js PWA guide](https://nextjs.org/docs/app/guides/progressive-web-apps), [Apple iPhone web-app installation](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/ios), [Chrome Android port forwarding](https://developer.chrome.com/docs/devtools/remote-debugging/local-server). Product installation and physical-device verification must be reported separately from automated manifest/service-worker/UI tests.
