import Link from "next/link";
import type { ReactNode } from "react";

import { CONTROLLER, CONTROLLER_ADDRESS, CONTROLLER_NUMBER, PRIVACY_EMAIL } from "@/features/privacy/privacy-notice";

// Terms of use in plain words (decision 193).
const link = "text-emerald-900 underline";

function Part({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-8">
      <h2 id={id} className="text-lg font-semibold">{title}</h2>
      <div className="mt-2 space-y-2 text-sm leading-relaxed">{children}</div>
    </section>
  );
}

export function TermsOfUse() {
  return <>
    <h1 className="text-2xl font-semibold">Terms of use</h1>
    <p className="mt-2 text-sm text-stone-600">Last updated 25 November 2026</p>
    <p className="mt-4 text-sm leading-relaxed">By creating an account or using DWELLGROUND you agree to these terms. Please read them with our <Link href="/privacy" className={link}>privacy notice</Link>.</p>
    <Part id="who" title="Who we are">
      <p>DWELLGROUND is run by {CONTROLLER} (business name number {CONTROLLER_NUMBER}), {CONTROLLER_ADDRESS}. Contact: <a href={`mailto:${PRIVACY_EMAIL}`} className={link}>{PRIVACY_EMAIL}</a>.</p>
    </Part>
    <Part id="what" title="What DWELLGROUND does">
      <p>DWELLGROUND helps renters find homes and contact owners directly, and shares reviewed notes about areas. We are not the landlord, an agent or a party to any rental agreement.</p>
      <p>Owners list their own homes. A listing marked &ldquo;Not checked yet&rdquo; has not been checked by us, and any check we do lowers the risk but cannot guarantee a home, its owner or its condition. Always view a home and confirm who owns it before you pay anything. DWELLGROUND does not take payments.</p>
    </Part>
    <Part id="account" title="Your account">
      <p>You must be 18 or over. Give true details, keep one account, and keep your password and sign-in codes private. You are responsible for what happens in your account.</p>
    </Part>
    <Part id="owners" title="If you list a home">
      <p>List only homes you own or have the right to rent out; you confirm this each time you list. Fake listings are removed and the account is banned. Keep the details, prices, charges and availability true and up to date, and show every charge a renter must pay. Use only photos you took or have permission to use.</p>
    </Part>
    <Part id="not-allowed" title="Not allowed">
      <ul className="list-disc space-y-1 pl-5">
        <li>False or misleading listings, scams or asking for money for a home you cannot rent out.</li>
        <li>Harassing, threatening or discriminating against anyone.</li>
        <li>Collecting other people&rsquo;s details, sending spam or getting around the contact protections.</li>
        <li>Copying the site by automated means, or trying to break into or overload it.</li>
      </ul>
    </Part>
    <Part id="action" title="Reports and what we may do">
      <p>You can report a listing from its page, or a person from your enquiry or viewing with them. If these terms are broken, we may hide listings, limit features or suspend or close an account.</p>
    </Part>
    <Part id="content" title="What you add">
      <p>You keep ownership of what you add. You allow us to store and show it as needed to run DWELLGROUND, as described in the privacy notice.</p>
    </Part>
    <Part id="service" title="The service">
      <p>DWELLGROUND is new and may change, pause or stop. We work to keep it available and safe but cannot promise it will always be free of interruptions or errors.</p>
      <p>As far as the law allows, we are not responsible for agreements between renters and owners or for losses that come from them. Nothing in these terms removes rights you have under Nigerian law.</p>
    </Part>
    <Part id="end" title="Ending">
      <p>You can <Link href="/account/closure" className={link}>close your account</Link> at any time.</p>
    </Part>
    <Part id="law" title="Law and changes">
      <p>These terms are governed by the laws of the Federal Republic of Nigeria. If we change them, we will show the new date at the top.</p>
    </Part>
  </>;
}
