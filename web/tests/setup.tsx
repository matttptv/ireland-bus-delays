import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); history.replaceState(null, "", "/"); localStorage.clear(); });
// jsdom has no canvas, layout or dialog.
vi.mock("../src/BusMap", () => ({ BusMap: ({ vehicles, route }: { vehicles: unknown[]; route: string | null }) => <div data-testid="map" data-route={route ?? ""}>{vehicles.length}</div> }));
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
Element.prototype.scrollIntoView = () => {};
HTMLDialogElement.prototype.showModal = function () { this.open = true; };
HTMLDialogElement.prototype.close = function () { this.open = false; };
