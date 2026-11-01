export type Account = {
  id: string;
  full_name: string;
  email: string;
  roles: string[];
  email_verified: boolean;
  phone_verified: boolean;
};

type ApiProblem = { detail?: string; errors?: { field: string; message: string }[] };

export class AccountError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
  }
}

async function read<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const problem = body as ApiProblem;
    const first = problem.errors?.[0]?.message;
    throw new AccountError(response.status, first ?? problem.detail ?? "Please try again shortly.");
  }
  return body as T;
}

export async function currentAccount(signal?: AbortSignal): Promise<Account> {
  return read<Account>(await fetch("/api/v1/auth/me", {
    credentials: "same-origin", cache: "no-store", signal,
  }));
}

async function mutation<T>(url: string, payload: unknown): Promise<T> {
  // Fetch a current, session-bound token for each mutation; retain it only in memory.
  const token = await read<{ csrf_token: string }>(await fetch("/api/v1/auth/csrf", {
    credentials: "same-origin", cache: "no-store",
  }));
  return read<T>(await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    cache: "no-store",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": token.csrf_token },
    body: JSON.stringify(payload),
  }));
}

export async function accountMutation<T>(path: string, payload: unknown): Promise<T> {
  return mutation<T>(`/api/v1/auth/${path}`, payload);
}

export async function propertyMutation<T>(path: string, payload: unknown): Promise<T> {
  return mutation<T>(`/api/v1/landlord/properties${path}`, payload);
}

export async function propertyQuery<T>(path = "", signal?: AbortSignal): Promise<T> {
  return read<T>(await fetch(`/api/v1/landlord/properties${path}`, {
    credentials: "same-origin", cache: "no-store", signal,
  }));
}

export async function propertyPhotoUpload<T>(propertyId: string, requestId: string, file: File): Promise<T> {
  const token = await read<{ csrf_token: string }>(await fetch("/api/v1/auth/csrf", {
    credentials: "same-origin", cache: "no-store",
  }));
  return read<T>(await fetch(`/api/v1/landlord/properties/${encodeURIComponent(propertyId)}/photos/${encodeURIComponent(requestId)}/upload`, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": token.csrf_token },
    body: file,
  }));
}

export async function propertyEvidenceUpload<T>(propertyId: string, purpose: string, requestId: string, file: File): Promise<T> {
  const token = await read<{ csrf_token: string }>(await fetch("/api/v1/auth/csrf", { credentials: "same-origin", cache: "no-store" }));
  return read<T>(await fetch(`/api/v1/landlord/properties/${encodeURIComponent(propertyId)}/evidence/${encodeURIComponent(purpose)}/${encodeURIComponent(requestId)}/upload`, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": token.csrf_token }, body: file,
  }));
}

export async function visitPhotoUpload<T>(propertyId: string, version: number, requestId: string, file: File): Promise<T> {
  const token = await read<{ csrf_token: string }>(await fetch("/api/v1/auth/csrf", { credentials: "same-origin", cache: "no-store" }));
  return read<T>(await fetch(`/api/v1/auth/visit-photos/${encodeURIComponent(propertyId)}/${version}/${encodeURIComponent(requestId)}/upload`, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": token.csrf_token, "X-Visit-Photo-Attestation": "confirmed" }, body: file,
  }));
}
