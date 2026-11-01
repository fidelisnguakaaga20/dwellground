import Link from "next/link";
import { AuthFrame } from "@/features/auth/auth-frame";

export default function TestEmailHelpPage() {
  return <AuthFrame>
    <h1 className="text-2xl font-semibold">Find your test email</h1>
    <p className="mt-4 leading-relaxed text-stone-600">DWELLGROUND has no live email provider yet. Messages do not go to Gmail, Outlook or your phone’s inbox.</p>
    <ol className="mt-6 list-decimal space-y-4 pl-5 text-sm leading-relaxed">
      <li><Link href="/register" className="text-emerald-900 underline">Create a synthetic account</Link>, such as <strong>founder@example.com</strong>. If you are signed into a different account, sign out first.</li>
      <li>Request a verification link for that same synthetic email address.</li>
      <li>On the laptop, open the DWELLGROUND project terminal and run:<code className="mt-3 block break-all rounded-lg bg-stone-100 p-3">.\.venv\Scripts\python.exe scripts/open_test_mail.py</code></li>
      <li>Enter your synthetic email when asked. The newest matching local link opens in your browser. Click <strong>Confirm email</strong>.</li>
    </ol>
    <p className="mt-6 text-sm leading-relaxed text-stone-600">For a password-reset message, use the same command with <code>--purpose reset</code>. Request a new link if the old one has expired or was already used. Verification links last 24 hours; reset links last 15 minutes.</p>
    <p className="mt-4 text-sm leading-relaxed text-stone-600">This helper reads private files on your laptop. It does not send email, expose an online inbox or mark an account verified automatically.</p>
    <Link href="/verify-email" className="mt-6 inline-block font-medium text-emerald-900 underline">Request a verification link</Link>
  </AuthFrame>;
}
