import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../src/App";

const route = (id: string, name: string, late: number, trips = 25) => ({ route_id: id, name, between: `${name} Town - City`, position: 1, trips, stops: 100, early_pct: 5, on_time_pct: 95 - late, late_pct: late, average_delay_s: 300 });
const detail = (id: string, name: string, extra = {}) => ({
  route_id: id, name, between: `${name} Town - City`, ranking: route(id, name, 40), hours: [{ hour: 8, stops: 10, late_pct: 40 }],
  directions: [
    { direction_id: 0, towards: `${name} City`, stops: [{ stop_id: "a", name: "First", buses: 3, average_delay_s: 60 }, { stop_id: "b", name: "Second", buses: 0, average_delay_s: null }] },
    { direction_id: 1, towards: `${name} Town`, stops: [{ stop_id: "c", name: "Other", buses: 1, average_delay_s: 400 }] },
  ], ...extra,
});

type Answer = [number, unknown];
let server: Record<string, Answer | (() => Answer)>, asked: string[];
beforeEach(() => {
  asked = [];
  server = {
    "GET summary": [200, { updated_at: "2026-12-30T18:00:00Z", first_day: "2026-12-30", last_day: "2026-12-30", trips: 1, stops: 1, early_pct: 10, on_time_pct: 67, late_pct: 23.2, slots_today: [105, 106] }],
    "GET vehicles": [200, { updated_at: "2026-12-30T18:00:00Z", vehicles: [{ latitude: 53, longitude: -6, route_id: "R1", route: "39A", towards: "City", delay_s: 60 }] }],
    "GET lines": [200, []],
    "GET routes?sort=late": [200, [route("R1", "39A", 40), route("R2", "16", 30)]],
    "GET routes?sort=on_time": [200, [route("R2", "16", 30), route("R1", "39A", 40)]],
    "GET routes/R1": [200, detail("R1", "39A")],
    "GET routes/R2": [200, detail("R2", "16")],
    "GET account": [401, { detail: "Sign in first" }],
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const name = `${init?.method ?? "GET"} ${url.replace("/api/v1/", "")}`;
    asked.push(name);
    const found = server[name], [status, body] = typeof found === "function" ? found() : found ?? [404, { detail: `No answer for ${name}` }];
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  }));
});
const start = () => { render(<App />); return userEvent.setup(); };

test("opens with the route that is late most often", async () => {
  start();
  expect(await screen.findByText("Late at 40% of its stops. On average, 5 min late.")).toBeVisible();
  expect(screen.getByRole("heading", { name: "39A City" })).toBeVisible();
  expect(screen.getByText(/23% of the stops recorded on 30 December/)).toBeVisible();
  expect(screen.getByTestId("map")).toHaveAttribute("data-route", "R1");
});

test("search opens a route and puts it in the address", async () => {
  server["GET search?q=16"] = [200, [{ route_id: "R2", name: "16", between: "x" }]];
  const user = start();
  await user.type(screen.getByLabelText("Route number or place"), "16{Enter}");
  expect(await screen.findByRole("heading", { name: "16 City" })).toBeVisible();
  expect(location.search).toBe("?route=R2");
  history.back();
  expect(await screen.findByRole("heading", { name: "39A City" })).toBeVisible();
});

test("search without a match says what to do and clears later", async () => {
  server["GET search?q=zzz"] = [200, []];
  const user = start();
  await user.type(screen.getByLabelText("Route number or place"), "zzz{Enter}");
  expect(await screen.findByText(/No bus route matches "zzz"/)).toBeVisible();
  await user.click(await screen.findByRole("button", { name: "Open route 16" }));
  await waitFor(() => expect(screen.queryByText(/No bus route matches/)).toBeNull());
});

test("sorting asks the API", async () => {
  const user = start();
  await screen.findByRole("button", { name: "Open route 39A" });
  await user.selectOptions(screen.getByLabelText("Sort by"), "on_time");
  await waitFor(() => expect(screen.getAllByRole("button", { name: /Open route/ })[0]).toHaveTextContent("16"));
});

test("direction can be changed, and a stop without data says so", async () => {
  const user = start();
  await screen.findByRole("heading", { name: "39A City" });
  expect(screen.getByText("No data")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Towards 39A Town" }));
  expect(screen.getByRole("heading", { name: "39A Town" })).toBeVisible();
});

test("route without delays explains why", async () => {
  history.replaceState(null, "", "/?route=R9");
  server["GET routes/R9"] = [200, detail("R9", "220", { ranking: null, directions: [], hours: [] })];
  start();
  expect(await screen.findByText(/No bus on this route has reported a delay/)).toBeVisible();
  expect(screen.getByText("Not enough trips recorded yet to judge this route.")).toBeVisible();
});

test("a stopped collector is not shown as live", async () => {
  server["GET vehicles"] = [200, { updated_at: "2026-12-30T18:00:00Z", vehicles: [] }];
  start();
  expect(await screen.findByText("Paused, last update at 18:00")).toBeVisible();
  expect(screen.getByText(/No live positions in the last 10 minutes/)).toBeVisible();
});

test("when the server is down the page says so and can try again", async () => {
  server["GET routes?sort=late"] = [503, { detail: "x" }];
  const user = start();
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The server is busy");
  server["GET routes?sort=late"] = [200, [route("R1", "39A", 40)]];
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("button", { name: "Open route 39A" })).toBeVisible();
});

test("an empty ranking is explained", async () => {
  server["GET routes?sort=late"] = [200, []];
  start();
  expect(await screen.findByText(/No route has 20 trips recorded yet/)).toBeVisible();
});

test("signing in, saving a route and creating a key", async () => {
  let signed = false, saved = false;
  server["GET account"] = () => (signed ? [200, { email: "ana@example.com" }] : [401, {}]);
  server["POST session"] = () => { signed = true; return [200, { email: "ana@example.com" }]; };
  server["GET favourites"] = () => [200, saved ? [route("R1", "39A", 40)] : []];
  server["PUT favourites/R1"] = () => { saved = true; return [204, null]; };
  server["GET keys"] = [200, []];
  server["POST keys"] = [201, { key_id: 1, name: "Laptop", hint: "wxyz", created_at: "2026-12-30T00:00:00Z", key: "bus_secret_wxyz" }];
  const user = start();
  await user.click(await screen.findByRole("button", { name: "Save route" }));
  await user.type(screen.getByLabelText("Email"), "ana@example.com");
  await user.type(screen.getByLabelText("Password"), "a long password");
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("heading", { name: "Your account" })).toBeVisible();
  await user.type(screen.getByLabelText("Name of the new key"), "Laptop");
  await user.click(screen.getByRole("button", { name: "Create key" }));
  expect(await screen.findByText("bus_secret_wxyz")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Close" }));
  await user.click(screen.getByRole("button", { name: "Save route" }));
  expect(await screen.findByRole("button", { name: "Saved" })).toHaveAttribute("aria-pressed", "true");
});

test("a wrong password shows the reason", async () => {
  server["POST session"] = [401, { detail: "Wrong email or password" }];
  const user = start();
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await user.type(screen.getByLabelText("Email"), "ana@example.com");
  await user.type(screen.getByLabelText("Password"), "a long password");
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Sign in" }));
  expect(await within(screen.getByRole("dialog")).findByRole("alert")).toHaveTextContent("Wrong email or password");
});

test("only returning members are asked for, and an ended session signs them out", async () => {
  start();
  await screen.findByRole("heading", { name: "39A City" });
  expect(asked).not.toContain("GET account");
  cleanup();
  localStorage.setItem("signed-in", "yes");
  start();
  await waitFor(() => expect(asked).toContain("GET account"));
  await waitFor(() => expect(localStorage.getItem("signed-in")).toBeNull());
  expect(screen.getByRole("button", { name: "Sign in" })).toBeVisible();
});

test("the blind rolls from the old route to the new one, and later updates do not cut it", async () => {
  const user = start();
  await screen.findByRole("heading", { name: "39A City" });
  await user.click(await screen.findByRole("button", { name: "Open route 16" }));
  await screen.findByRole("heading", { name: "16 City" });
  await user.type(screen.getByLabelText("Route number or place"), "1");
  const leaves = [...document.querySelectorAll(".turning .leaf b")].map((leaf) => leaf.textContent);
  expect(leaves).toEqual(["39A", "16"]);
});
