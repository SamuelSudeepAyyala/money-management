import { readFileSync } from "node:fs";

// Just enough of the Scriptable app to run public/moneyflow-widget.js in tests.
export type Node = { kind: "text" | "image" | "spacer" | "stack"; children: Node[]; [key: string]: unknown };

const stack = (extra: Record<string, unknown> = {}): Node => {
  const node: Node = { kind: "stack", children: [], ...extra };
  const add = (child: Node) => { node.children.push(child); return child; };
  return Object.assign(node, {
    addText: (value: string) => add({ kind: "text", value, children: [] }),
    addSpacer: (size?: number) => add({ kind: "spacer", size, children: [] }),
    addStack: () => add(stack()),
    addImage: (image: unknown) => add({ kind: "image", image, children: [], applyFittingContentMode: () => undefined }),
    layoutVertically: () => { node.vertical = true; }, centerAlignContent: () => undefined, topAlignContent: () => { node.top = true; },
    setPadding: () => undefined, presentLarge: async () => undefined
  });
};

export type Reply = { status: number; body: unknown } | "offline";
type Options = { family?: string; parameter?: string; keychain?: Map<string, string>; reply?: Reply; typedKey?: string };

export async function runWidgetScript({ family, parameter = "", keychain = new Map(), reply = "offline", typedKey = "" }: Options) {
  const requests: { url: string; headers?: Record<string, string> }[] = []; const alerts: string[] = []; let widget: Node | undefined;
  class Request { headers?: Record<string, string>; response = { statusCode: 0 }; constructor(public url: string) {} async loadString() { requests.push({ url: this.url, headers: this.headers }); if (reply === "offline") throw new Error("offline"); this.response.statusCode = reply.status; return JSON.stringify(reply.body); } }
  class Alert { title = ""; addAction() {} addCancelAction() {} addDestructiveAction() {} addSecureTextField() {} textFieldValue() { return typedKey; } async presentAlert() { alerts.push(this.title); return 0; } async presentSheet() { alerts.push(this.title); return -1; } }
  class Color { constructor(public hex: string, public alpha = 1) {} }
  class Path { d = ""; private add(command: string, ...points: { x: number; y: number }[]) { this.d += command + points.map(point => `${point.x} ${point.y}`).join(" "); } move(point: Point) { this.add("M", point); } addLine(point: Point) { this.add("L", point); } addCurve(point: Point, first: Point, second: Point) { this.add("C", first, second, point); } closeSubpath() { this.d += "Z"; } addRoundedRect(rect: { width: number; height: number }) { this.d += `M0 0H${rect.width}V${rect.height}H0Z`; } }
  class DrawContext { size = { width: 0, height: 0 }; shapes: unknown[] = []; path = new Path(); fill?: Color; stroke?: Color; line = 1; addPath(path: Path) { this.path = path; } setFillColor(color: Color) { this.fill = color; } setStrokeColor(color: Color) { this.stroke = color; } setLineWidth(width: number) { this.line = width; } fillPath() { this.shapes.push({ d: this.path.d, fill: this.fill }); } strokePath() { this.shapes.push({ d: this.path.d, stroke: this.stroke, line: this.line }); } getImage() { return { size: this.size, shapes: this.shapes }; } }
  class Point { constructor(public x: number, public y: number) {} }
  const font = (weight: number) => (size: number) => ({ size, weight });
  const globals = {
    Request, Alert, Color, DrawContext, Path, Point, LinearGradient: class {}, SFSymbol: { named: (name: string) => ({ image: { symbol: name } }) },
    Size: class { constructor(public width: number, public height: number) {} }, Rect: class { constructor(public x: number, public y: number, public width: number, public height: number) {} },
    Font: { systemFont: font(400), mediumSystemFont: font(500), boldRoundedSystemFont: font(700) },
    ListWidget: function () { return stack({ vertical: true }); },
    Keychain: { contains: (name: string) => keychain.has(name), get: (name: string) => keychain.get(name), set: (name: string, value: string) => { keychain.set(name, value); }, remove: (name: string) => { keychain.delete(name); } },
    config: { runsInWidget: Boolean(family), widgetFamily: family }, args: { widgetParameter: parameter },
    Script: { setWidget: (value: Node) => { widget = value; }, complete: () => undefined }
  };
  const AsyncFunction = (async () => undefined).constructor as new (...parts: string[]) => (...values: unknown[]) => Promise<void>;
  await new AsyncFunction(...Object.keys(globals), readFileSync("public/moneyflow-widget.js", "utf8"))(...Object.values(globals));
  return { widget: widget as Node, requests, alerts, keychain };
}

export const widgetText = (node: Node): string[] => [...(node.kind === "text" ? [String(node.value)] : []), ...node.children.flatMap(widgetText)];
