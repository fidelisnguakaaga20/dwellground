// Convert naira text to integer kobo exactly. Business totals come from the API.
export function parseNaira(text: string): number | null {
  const value = text.trim();
  if (!value) return null;
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) throw new Error("Enter naira amounts with up to two decimal places, without commas.");
  const [whole, fraction = ""] = value.split(".");
  const kobo = BigInt(whole) * BigInt(100) + BigInt(fraction.padEnd(2, "0"));
  if (kobo > BigInt("100000000000000")) throw new Error("This amount exceeds the local draft limit.");
  return Number(kobo);
}

export function nairaText(kobo: number | null): string {
  if (kobo === null) return "";
  const value = BigInt(kobo);
  return `${value / BigInt(100)}.${String(value % BigInt(100)).padStart(2, "0")}`;
}

export function formatNaira(kobo: number | null): string {
  if (kobo === null) return "Unknown";
  const value = BigInt(kobo);
  return `₦${(value / BigInt(100)).toLocaleString("en-NG")}.${String(value % BigInt(100)).padStart(2, "0")}`;
}
