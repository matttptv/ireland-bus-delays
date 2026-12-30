import type { Line, Vehicle } from "./api";
import { timing } from "./format";

export type Area = "Dublin" | "Waterford" | "Ireland";
type View = [longitude: number, latitude: number, height: number];
const AREAS: Record<Area, View> = { Dublin: [-6.29, 53.345, 0.36], Waterford: [-7.11, 52.245, 0.13], Ireland: [-8.1, 53.35, 4.2] };
export const AREA_NAMES = Object.keys(AREAS) as Area[];
const TOWNS: [string, number, number][] = [
  ["Dublin", -6.26, 53.35], ["Cork", -8.47, 51.9], ["Galway", -9.05, 53.27], ["Limerick", -8.63, 52.66], ["Waterford", -7.11, 52.26],
  ["Sligo", -8.47, 54.27], ["Letterkenny", -7.73, 54.95], ["Athlone", -7.94, 53.42], ["Tralee", -9.7, 52.27], ["Dundalk", -6.4, 54],
];
const COLORS = { ground: "#0b3a37", road: "#2f6f68", chosen: "#ffd44a", none: "#6fa29a", early: "#5fb0f0", on: "#dfeae6", late: "#ff7a45" };
/** In Ireland a degree of longitude is about 0.6 of a degree of latitude. */
const X = (longitude: number) => longitude * 0.6;

export function dot(delay: number | null): { kind: "none" | "early" | "on" | "late"; radius: number } {
  if (delay === null) return { kind: "none", radius: 2 };
  const kind = timing(delay);
  return { kind, radius: kind === "early" ? 3.2 : kind === "on" ? 2.6 : Math.min(3.4 + delay / 220, 9) };
}

export interface Hover { vehicle: Vehicle; x: number; y: number }

/** The country drawn by its bus routes. There is no base map underneath. */
export class MapView {
  private pen: CanvasRenderingContext2D;
  private view: View = [...AREAS.Dublin];
  private size = { w: 0, h: 0, ratio: 1 };
  private lines: { route: string; path: Path2D }[] = [];
  private vehicles: Vehicle[] = [];
  private shown: Hover[] = [];
  private chosen: string | null = null;
  private grab: { x: number; y: number; view: View } | null = null;
  private frame = 0;
  private stop = new AbortController();
  private observer = new ResizeObserver(() => this.resize());

  constructor(private canvas: HTMLCanvasElement, private onHover: (hover: Hover | null) => void) {
    this.pen = canvas.getContext("2d")!;
    const listen = <K extends keyof HTMLElementEventMap>(type: K, handler: (event: HTMLElementEventMap[K]) => void) =>
      canvas.addEventListener(type, handler, { signal: this.stop.signal });
    listen("pointerdown", (event) => {
      if (event.pointerType !== "mouse") return;
      this.cancel();
      this.grab = { x: event.clientX, y: event.clientY, view: [...this.view] };
      canvas.setPointerCapture(event.pointerId);
    });
    const release = () => { this.grab = null; };
    listen("pointerup", release);
    listen("pointercancel", release);
    listen("pointerleave", () => onHover(null));
    listen("pointermove", (event) => this.move(event));
    listen("click", (event) => this.move(event));
    this.observer.observe(canvas);
    this.resize();
  }

  destroy() { this.cancel(); this.stop.abort(); this.observer.disconnect(); }

  setLines(lines: Line[]) {
    this.lines = lines.map(({ route_id, points }) => {
      const path = new Path2D();
      for (let i = 0; i + 1 < points.length; i += 2) path[i ? "lineTo" : "moveTo"](X(points[i]! / 1e4), -points[i + 1]! / 1e4);
      return { route: route_id, path };
    });
    this.paint();
  }
  setVehicles(vehicles: Vehicle[]) { this.vehicles = vehicles; this.paint(); }
  setRoute(route: string | null) { this.chosen = route; this.paint(); }

  go(area: Area) {
    this.cancel();
    this.onHover(null);
    const from = [...this.view] as View, to = AREAS[area], start = performance.now();
    const time = matchMedia("(prefers-reduced-motion: reduce)").matches ? 1 : 900;
    const step = (now: number) => {
      const t = Math.min(Math.max((now - start) / time, 0), 1), eased = t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2;
      this.view = [from[0] + (to[0] - from[0]) * eased, from[1] + (to[1] - from[1]) * eased, from[2] * (to[2] / from[2]) ** eased];
      this.paint();
      if (t < 1) this.frame = requestAnimationFrame(step);
    };
    this.frame = requestAnimationFrame(step);
  }

  private cancel() { cancelAnimationFrame(this.frame); }

  private resize() {
    const { width, height } = this.canvas.getBoundingClientRect(), ratio = Math.min(devicePixelRatio || 1, 2);
    this.size = { w: width, h: height, ratio };
    this.canvas.width = width * ratio;
    this.canvas.height = height * ratio;
    this.paint();
  }

  /** On wide screens the map keeps clear of the text on the left. */
  private place() {
    const wide = innerWidth > 832, { w, h } = this.size;
    const scale = Math.min(h / this.view[2], (wide ? w * 0.55 : w) / (this.view[2] * 0.62));
    return { scale, x: w * (wide ? 0.7 : 0.5) - X(this.view[0]) * scale, y: h * 0.5 + this.view[1] * scale };
  }

  private move(event: PointerEvent | MouseEvent) {
    if (this.grab) {
      const { scale } = this.place(), { x, y, view } = this.grab;
      this.view = [view[0] - (event.clientX - x) / scale / 0.6, view[1] + (event.clientY - y) / scale, view[2]];
      if (event.clientX !== x || event.clientY !== y) { this.onHover(null); this.paint(); }
      return;
    }
    const box = this.canvas.getBoundingClientRect(), x = event.clientX - box.left, y = event.clientY - box.top;
    let best: Hover | null = null, near = 14;
    for (const item of this.shown) {
      const distance = Math.hypot(item.x - x, item.y - y);
      if (distance < near) { near = distance; best = item; }
    }
    this.onHover(best);
  }

  private paint() {
    const { pen, size: { w, h, ratio } } = this, { scale, x, y } = this.place(), close = this.view[2] < 1;
    if (!w || !h) return;
    pen.setTransform(ratio, 0, 0, ratio, 0, 0);
    pen.clearRect(0, 0, w, h);
    pen.setTransform(ratio * scale, 0, 0, ratio * scale, ratio * x, ratio * y);
    pen.lineJoin = "round";
    pen.strokeStyle = COLORS.road;
    pen.lineWidth = (close ? 1.3 : 0.9) / scale;
    for (const line of this.lines) pen.stroke(line.path);
    pen.strokeStyle = COLORS.chosen;
    pen.lineWidth = 3 / scale;
    for (const line of this.lines) if (line.route === this.chosen) pen.stroke(line.path);

    pen.setTransform(ratio, 0, 0, ratio, 0, 0);
    this.shown = this.vehicles.map((vehicle) => ({ vehicle, x: X(vehicle.longitude) * scale + x, y: -vehicle.latitude * scale + y }));
    const dots = this.shown.map((item) => ({ ...item, ...dot(item.vehicle.delay_s) })).sort((a, b) => a.radius - b.radius);
    for (const item of dots) {
      pen.beginPath();
      pen.arc(item.x, item.y, item.radius * (close ? 1.35 : 0.7), 0, 7);
      pen.lineWidth = 1.2;
      if (item.kind !== "none") { pen.fillStyle = COLORS[item.kind]; pen.fill(); }
      pen.strokeStyle = item.kind === "none" ? COLORS.none : COLORS.ground;
      pen.stroke();
    }
    if (!close) this.paintTowns(scale, x, y);
  }

  private paintTowns(scale: number, x: number, y: number) {
    const { pen, size: { w } } = this;
    pen.font = '600 15px "Sofia Sans", sans-serif';
    pen.textBaseline = "middle";
    pen.lineWidth = 4;
    pen.strokeStyle = COLORS.ground;
    pen.fillStyle = "#fff";
    for (const [name, longitude, latitude] of TOWNS) {
      const left = longitude < -8.8 || name === "Letterkenny", top = -latitude * scale + y;
      const at = X(longitude) * scale + x + (left ? -16 : name === "Dublin" ? 34 : 16);
      pen.textAlign = at < 60 ? "left" : at > w - 60 ? "right" : left ? "right" : "left";
      pen.strokeText(name, at, top);
      pen.fillText(name, at, top);
    }
  }
}
