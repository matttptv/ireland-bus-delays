export interface RouteName { route_id: string; name: string; between: string | null }
export interface Route extends RouteName {
  position: number; trips: number; stops: number;
  early_pct: number; on_time_pct: number; late_pct: number; average_delay_s: number;
}
export interface Stop { stop_id: string; name: string; buses: number; average_delay_s: number | null }
export interface Direction { direction_id: number; towards: string | null; stops: Stop[] }
export interface Hour { hour: number; stops: number; late_pct: number }
export interface RouteDetail extends RouteName { ranking: Route | null; directions: Direction[]; hours: Hour[] }
export interface Vehicle {
  latitude: number; longitude: number; route_id: string | null; route: string | null; towards: string | null; delay_s: number | null;
}
export interface Vehicles { updated_at: string | null; vehicles: Vehicle[] }
export interface Line { route_id: string; points: number[] }
export interface Summary {
  updated_at: string | null; first_day: string | null; last_day: string | null; trips: number; stops: number;
  early_pct: number | null; on_time_pct: number | null; late_pct: number | null; slots_today: number[];
}
export interface Key { key_id: number; name: string; hint: string; created_at: string }
export interface NewKey extends Key { key: string }
export type Sort = "late" | "on_time" | "early" | "average";

export class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

const FRIENDLY: Record<number, string> = {
  0: "Could not reach the server. Check your connection and try again.",
  422: "Check the fields and try again.",
  429: "Too many requests. Wait a minute and try again.",
  502: "The server is starting. Try again in a moment.",
  503: "The server is busy. Try again in a moment.",
};

export async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1/${path}`, {
      method, body: body === undefined ? undefined : JSON.stringify(body),
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
  } catch {
    throw new ApiError(0, FRIENDLY[0]!);
  }
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (response.ok) return data as T;
  const detail = (data as { detail?: unknown } | null)?.detail;
  throw new ApiError(response.status, FRIENDLY[response.status] ?? (typeof detail === "string" ? detail : "Something failed. Try again."));
}

export const routePath = (id: string) => `routes/${encodeURIComponent(id)}`;
export const messageOf = (error: unknown) => (error instanceof ApiError ? error.message : "Something failed. Try again.");
