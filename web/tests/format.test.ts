import { delayText, duration, period, timeOf, timing } from "../src/format";
import { dot } from "../src/map";

test.each([[0, "on schedule"], [29, "on schedule"], [-20, "on schedule"], [90, "2 min late"], [-120, "2 min early"]])("%i s is %s", (seconds, text) => {
  expect(delayText(seconds)).toBe(text);
});
test.each([[-61, "early"], [-60, "on"], [300, "on"], [301, "late"]])("the limits match the API: %i s is %s", (seconds, kind) => {
  expect(timing(seconds)).toBe(kind);
});
test("times are in Dublin, also in summer", () => {
  expect(timeOf("2026-12-30T18:07:37Z")).toBe("18:07");
  expect(timeOf("2026-07-01T23:30:00Z")).toBe("00:30");
});
test("period and duration", () => {
  expect(period("2026-12-30", "2026-12-30")).toBe("on 30 December");
  expect(period("2026-12-30", "2027-01-05")).toBe("from 30 December to 5 January");
  expect([0, 40, 60, 130].map(duration)).toEqual(["0 minutes", "40 minutes", "1 hour", "2 hours and 10 minutes"]);
});
test("dots grow with the delay up to a limit, and no data is not on time", () => {
  expect(dot(null).kind).toBe("none");
  expect(dot(0).kind).toBe("on");
  expect(dot(600).radius).toBeLessThan(dot(1200).radius);
  expect(dot(99999).radius).toBe(9);
});
