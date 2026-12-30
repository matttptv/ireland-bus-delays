export function delayText(seconds: number): string {
  const minutes = Math.round(Math.abs(seconds) / 60);
  return minutes === 0 ? "on schedule" : `${minutes} min ${seconds < 0 ? "early" : "late"}`;
}

export const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
export const percent = (value: number) => `${Math.round(value)}%`;

export type Timing = "early" | "on" | "late";
/** On time: from 1 minute early to 5 minutes late, the same rule as the API. */
export const timing = (seconds: number): Timing => (seconds < -60 ? "early" : seconds > 300 ? "late" : "on");

const dublin = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-IE", { timeZone: "Europe/Dublin", ...options });
const clock = dublin({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const day = new Intl.DateTimeFormat("en-IE", { timeZone: "UTC", day: "numeric", month: "long" });
export const timeOf = (iso: string) => clock.format(new Date(iso));

export function period(first: string, last: string): string {
  const from = day.format(new Date(first)), to = day.format(new Date(last));
  return from === to ? `on ${to}` : `from ${from} to ${to}`;
}

export function duration(minutes: number): string {
  const hours = Math.floor(minutes / 60), rest = minutes % 60;
  const parts = [hours && `${hours} ${hours === 1 ? "hour" : "hours"}`, rest && `${rest} minutes`].filter(Boolean);
  return parts.join(" and ") || "0 minutes";
}
