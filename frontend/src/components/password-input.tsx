"use client";

import { useEffect, useState, type InputHTMLAttributes } from "react";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "type"> & {
  id: string;
  revealLabel?: string;
};

export function PasswordInput({ id, className = "", disabled, revealLabel = "password", ...props }: Props) {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const hide = () => setVisible(false);
    const visibility = () => { if (document.hidden) hide(); };
    window.addEventListener("pagehide", hide);
    window.addEventListener("blur", hide);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("blur", hide);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, []);
  return <div className="relative">
    <input {...props} id={id} type={visible ? "text" : "password"} disabled={disabled} className={`${className} pr-14`} />
    <button type="button" disabled={disabled} onClick={() => setVisible((previous) => !previous)} aria-label={`${visible ? "Hide" : "Show"} ${revealLabel}`} aria-controls={id} aria-pressed={visible} className="absolute right-1 top-1/2 mt-1 flex size-11 -translate-y-1/2 items-center justify-center rounded-md text-stone-600 hover:bg-stone-100 focus-visible:outline-2 focus-visible:outline-emerald-800 disabled:opacity-50">
      <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="size-5">
        <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
        <circle cx="12" cy="12" r="3" />
        {visible && <path d="m3 3 18 18" />}
      </svg>
    </button>
  </div>;
}
