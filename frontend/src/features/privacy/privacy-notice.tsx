import Link from "next/link";
import type { ReactNode } from "react";

// Privacy notice (NDPA 2023, sections 27 and 34-38; decision 193). Plain words; the facts come
// from docs/PRIVACY_REVIEW_PACK.md and must change with it.
export const CONTROLLER = "NGU Top Products and Services";
export const CONTROLLER_NUMBER = "3628239";
export const CONTROLLER_ADDRESS = "13 Isty Albara Street, Harmony Estate, Dawaki, Abuja";
export const PRIVACY_EMAIL = "ngutopproductsandservices@gmail.com";

const link = "text-emerald-900 underline";

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-8">
      <h2 id={id} className="text-lg font-semibold">{title}</h2>
      <div className="mt-2 space-y-2 text-sm leading-relaxed">{children}</div>
    </section>
  );
}

function List({ items }: { items: ReactNode[] }) {
  return <ul className="list-disc space-y-1 pl-5">{items.map((item, index) => <li key={index}>{item}</li>)}</ul>;
}

export function PrivacyNoticeIntro() {
  return <>
    <h1 className="text-2xl font-semibold">Privacy notice</h1>
    <p className="mt-2 text-sm text-stone-600">Last updated 23 November 2026</p>
    <p className="mt-4 text-sm leading-relaxed">This notice explains what DWELLGROUND collects about you, why, who can see it, how long we keep it and how to use your rights under the Nigeria Data Protection Act 2023.</p>
    <Section id="who" title="Who we are">
      <p>DWELLGROUND is run by {CONTROLLER} (business name registered with the Corporate Affairs Commission, number {CONTROLLER_NUMBER}), {CONTROLLER_ADDRESS}, which is responsible for your data. For any privacy question or request, email <a href={`mailto:${PRIVACY_EMAIL}`} className={link}>{PRIVACY_EMAIL}</a>.</p>
    </Section>
    <Section id="collect" title="What we collect">
      <List items={[
        "Your account: name, email address and password (stored only in a scrambled form that cannot be turned back into the password).",
        "Your phone number, if you add and confirm it.",
        "If you choose Google sign-in: your Google account ID and the email Google gives us.",
        "If you list a home: its address, description, rooms, features, prices and charges, availability and photos.",
        "If a staff member visits the home with your permission: the visit details and photos taken that day.",
        "What you do on DWELLGROUND: saved listings, house alerts (area, type and top rent, kept 90 days), enquiry messages, viewing requests, feedback, rental outcomes and reports you make.",
        "Security records: when you sign in or out, reset your password or change security settings. Your internet address is used only in a scrambled form to stop password guessing; it is not stored with your account.",
      ]} />
      <p>We do not collect your date of birth, NIN, BVN, bank or card details, or your location. No advertising or tracking code runs on our pages.</p>
    </Section>
    <Section id="why" title="Why we use it">
      <List items={[
        "To run your account and the service you asked for: searching, listing, enquiries and viewings (our agreement with you).",
        "To keep DWELLGROUND safe: checking listings before they are shown, stopping fraud and abuse, and handling reports (our legitimate interest in a safe service).",
        "With your permission: sharing your phone number or address, visit photos and Google sign-in. You can withdraw permission at any time; it does not affect what was done before.",
        "To meet legal duties, such as keeping payment records for tax when payments exist.",
      ]} />
      <p>We never sell your data or use it for advertising.</p>
    </Section>
    <Section id="see" title="Who can see it">
      <List items={[
        "Renters see only the checked listing details. A home's exact address is never public; the owner may share it with a renter who has a confirmed viewing, until a day after the viewing.",
        "Your phone number is shown to the other person only if you turn on sharing. Every time it is shown is recorded, and the number of times is limited.",
        "Staff see only what their job needs. They sign in with a password and an authenticator, and documents and visit photos open only for a short, recorded time tied to one review.",
        "Someone you report never sees the report or who made it.",
      ]} />
    </Section>
    <Section id="providers" title="Companies that help us">
      <List items={[
        "DigitalOcean stores our servers and data in London, United Kingdom.",
        "Cloudflare carries all traffic between your device and our servers, so it sees your internet address.",
        "Google handles sign-in only if you choose Google sign-in.",
        "Brevo, in France, sends our emails, so it sees your email address and the message.",
        "Termii, in Nigeria, sends our text messages, such as phone codes, so it sees your phone number and the message.",
      ]} />
      <p>Apart from Termii, these companies are outside Nigeria. They may use your data only to provide their service to us, and we choose providers that protect it. Before we use any new provider, we will update this notice.</p>
    </Section>
  </>;
}

export function PrivacyNoticeRest() {
  return <>
    <Section id="rights" title="Your rights">
      <List items={[
        <>See and copy your data: <Link href="/account/privacy" className={link}>download your data</Link> at any time. To protect people who make reports, reports about you are not included.</>,
        "Correct your data: change your details on your account and listing pages, or email us.",
        <>Delete your data: <Link href="/account/closure" className={link}>close your account</Link>. You can reopen it within 30 days; after that, your name, email, phone and Google link are removed for good.</>,
        "Withdraw permission for phone sharing, address sharing, visit photos or Google sign-in at any time.",
        "Object to or ask us to limit how we use your data: email us.",
      ]} />
      <p>We answer requests by email within 30 days. If you are not satisfied, you can complain to the Nigeria Data Protection Commission (ndpc.gov.ng).</p>
    </Section>
    <Section id="security" title="How we protect it">
      <p>Secure connections only, scrambled passwords, protection against forged requests, limits on repeated attempts, authenticators for staff, uploads kept apart until checked, and recorded access to documents and photos. Our servers accept no direct web connections. If a breach puts your rights at risk, we will tell the Nigeria Data Protection Commission within 72 hours and tell you without delay.</p>
    </Section>
    <Section id="children" title="Children">
      <p>DWELLGROUND is for adults aged 18 or over. We do not knowingly collect data about children.</p>
    </Section>
    <Section id="changes" title="Changes">
      <p>We will update this notice when what we collect or who helps us changes, and show the new date at the top. See also our <Link href="/terms" className={link}>terms of use</Link>.</p>
    </Section>
  </>;
}
