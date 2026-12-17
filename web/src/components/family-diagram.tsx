"use client";

/**
 * GoJS family tree for Explore mode.
 *
 * Next.js SSR workaround, in two layers:
 *   1. `explore.tsx` loads this file with `dynamic(() => import(...), { ssr: false })`,
 *      so the server never renders or evaluates it.
 *   2. Every GoJS object is created inside `useEffect`, which only runs in the
 *      browser, and is released in the effect cleanup (`diagram.div = null`).
 *
 * TypeScript: the raw payload is `RawFamilyData`. `toGraphLinksModel` maps it to
 * `CoupleNodeData | UnionNodeData` and `FamilyLinkData` (people are the
 * `PersonItemData` items inside a couple). Those types are passed to
 * `GraphLinksModel<...>` below, so templates and bindings are checked against them.
 *
 * Layout: a couple is ONE node holding both cards, so spouses always sit side by
 * side. A small union dot sits below each couple and children hang from it, so
 * a child's two parent links meet in one place and never cross other families.
 *
 * Two layout modes (`LayoutMode`), both computed in plain functions in
 * `lib/tree-layout.ts`:
 *   - generations: one row per generation band, counted from the present.
 *   - absolute: the same left-to-right order, but each card's height comes
 *     from its birth year at a fixed scale (`yForYear`).
 */

import * as go from "gojs";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import {
  applyBranch,
  computeVisibility,
  everyoneOf,
  toGraphLinksModel,
  type CardAction,
  type FamilyIndex,
  type FamilyLinkData,
  type FamilyNodeData,
  type PersonItemData,
  type RawFamilyData,
} from "@/lib/family-model";
import {
  PIXELS_PER_YEAR,
  estimatedLabel,
  resolveOverlaps,
  unionDotPositions,
  yForYear,
  type Box,
  type LayoutMode,
  type Point,
  type PortOffset,
} from "@/lib/tree-layout";

const LAYOUT_KEY = "familyTree.layout";
const CONTROLS_KEY = "familyTree.controlsOpen";

function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const value = window.localStorage.getItem(key);
    return allowed.includes(value as T) ? (value as T) : fallback;
  } catch {
    return fallback;
  }
}

function store(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Private browsing or storage disabled: the choice just is not remembered.
  }
}

const COLORS = {
  male: "#3b6ea5",
  female: "#b5527a",
  unknown: "#8a8577",
  card: "#fffdf8",
  cardBorder: "#d8cfba",
  ink: "#1c1915",
  muted: "#6f6a5c",
  parentLink: "#5b5648",
  spouseLink: "#c19a3b",
  accent: "#1f4d3a",
  estimate: "#9a6b12",
} as const;

const SERIF = "'Source Serif 4', Georgia, serif";
const SANS = "'Source Sans 3', system-ui, sans-serif";

const sexColor = (sex: PersonItemData["sex"]): string => COLORS[sex];
const sexGlyph = (sex: PersonItemData["sex"]): string => (sex === "male" ? "♂" : sex === "female" ? "♀" : "•");

/**
 * Puts every generation on one row. Couple rows alternate with union rows, so
 * a couple, their union dot, and their children are always on three adjacent
 * rows. GoJS requires `source.layer > target.layer` along every link.
 */
class GenerationLayout extends go.LayeredDigraphLayout {
  protected override assignLayers(): void {
    const network = this.network;
    if (!network) return;
    const vertexes = [...network.vertexes] as go.LayeredDigraphVertex[];
    const dataOf = (vertex: go.LayeredDigraphVertex) => vertex.node?.data as FamilyNodeData | undefined;
    const generations = vertexes.map((v) => dataOf(v)?.generation).filter((g): g is number => g !== undefined);
    const deepest = generations.length > 0 ? Math.max(...generations) : 0;

    const raw = new Map<go.LayeredDigraphVertex, number>();
    for (const vertex of vertexes) {
      const data = dataOf(vertex);
      raw.set(vertex, 2 * (deepest - (data?.generation ?? 0)) + (data?.category === "union" ? 0 : 1));
    }
    // Close gaps left by hidden generations.
    const distinct = [...new Set(raw.values())].sort((a, b) => a - b);
    for (const [vertex, layer] of raw) vertex.layer = distinct.indexOf(layer);
  }
}

/**
 * Generations: the layered rows above. Absolute: keep the left-to-right order
 * the layered layout chose (couples together, children under parents), then
 * move each couple to the height of its oldest shown member's birth year,
 * nudge overlapping couples sideways, and put each union dot just below its
 * couple.
 */
class FamilyLayout extends GenerationLayout {
  mode: LayoutMode = "generations";

  protected override commitNodes(): void {
    super.commitNodes();
    if (this.mode === "absolute" && this.network) placeByBirthYear(this.network);
  }

  /** The layered router uses its own row positions, so after the move links route themselves. */
  protected override commitLinks(): void {
    if (this.mode !== "absolute") {
      super.commitLinks();
      return;
    }
    for (const edge of this.network?.edges ?? []) edge.link?.invalidateRoute();
  }
}

/** Where `element` sits inside `node`, from the node's top-left corner. */
function offsetInNode(node: go.Node, element: go.GraphObject): go.Rect {
  const inner = element.getDocumentBounds();
  const outer = node.actualBounds;
  return new go.Rect(inner.x - outer.x, inner.y - outer.y, inner.width, inner.height);
}

/**
 * Absolute layout. Every position is computed from the new top-left corner
 * of each couple plus the offset of a card inside it, measured first with
 * `ensureBounds`. Reading an element's document bounds after a move is not
 * safe here: when the layout runs in the same transaction that changed the
 * card offsets (switching layouts, showing or hiding people), those bounds
 * can still be the ones from before, and a union dot then lands where the
 * couple used to be (for example below its own child).
 */
function placeByBirthYear(network: go.LayoutNetwork): void {
  const couples: { node: go.Node; key: string; top: number }[] = [];
  const unions: go.Node[] = [];
  for (const vertex of network.vertexes) {
    const node = vertex.node;
    if (!node || !node.isVisible()) continue;
    node.ensureBounds();
    const data = node.data as FamilyNodeData;
    if (data.category === "union") {
      unions.push(node);
      continue;
    }
    const shown = data.members.filter((member) => member.shown);
    if (shown.length === 0) continue;
    const oldest = shown.reduce((a, b) => (b.birthYear < a.birthYear ? b : a));
    // The oldest card's outline sits this far below the node's top edge.
    const card = node.findItemPanelForData(oldest)?.elt(0);
    const inset = card ? offsetInNode(node, card).y : 0;
    couples.push({ node, key: data.key, top: yForYear(oldest.birthYear) - inset });
  }

  const boxes: Box[] = couples.map(({ node, key, top }) => ({
    key,
    x: node.actualBounds.x,
    y: top,
    w: node.actualBounds.width,
    h: node.actualBounds.height,
  }));
  const xs = resolveOverlaps(boxes);
  const corners = new Map<string, Point>();
  for (const { node, key, top } of couples) corners.set(key, { x: xs.get(key) ?? node.actualBounds.x, y: top });

  // Parent cards inside their couples, measured before anything moves.
  const ports: PortOffset[] = [];
  for (const union of unions) {
    for (const link of union.findLinksInto()) {
      const node = link.fromNode;
      const port = link.fromPort;
      if (!node || !port || !link.isVisible()) continue;
      const couple = (node.data as FamilyNodeData).key;
      if (!corners.has(couple)) corners.set(couple, { x: node.actualBounds.x, y: node.actualBounds.y });
      const offset = offsetInNode(node, port);
      ports.push({ couple, union: (union.data as FamilyNodeData).key, x: offset.x, y: offset.y, w: offset.width, h: offset.height });
    }
  }
  const dots = unionDotPositions(corners, ports);

  for (const { node, key } of couples) {
    const corner = corners.get(key)!;
    node.moveTo(corner.x, corner.y);
  }
  for (const union of unions) {
    const dot = dots.get((union.data as FamilyNodeData).key);
    if (dot) union.location = new go.Point(dot.x, dot.y);
  }
}

type SetPerson = <K extends "yOffset" | "estimateNote">(person: PersonItemData, key: K, value: PersonItemData[K]) => void;

/** Sets plain data before the model exists. */
const setPlain: SetPerson = (person, key, value) => {
  person[key] = value;
};

/** Sets data through the model, inside a transaction, so bindings update. */
const setThrough =
  (model: go.Model): SetPerson =>
  (person, key, value) =>
    model.set(person, key, value);

/** Per-card data that depends on the layout mode: card offsets and estimate notes. */
function modeData(index: FamilyIndex, mode: LayoutMode, set: SetPerson): void {
  for (const couple of index.couples) {
    const shown = couple.members.filter((member) => member.shown);
    const oldest = shown.length > 0 ? Math.min(...shown.map((member) => member.birthYear)) : 0;
    for (const member of couple.members) {
      const absolute = mode === "absolute" && member.shown;
      set(member, "yOffset", absolute ? (member.birthYear - oldest) * PIXELS_PER_YEAR : 0);
      set(member, "estimateNote", absolute && member.estimated ? estimatedLabel(member.birthYear) : "");
    }
  }
}

type CardHandler = (personKey: string, action: CardAction) => void;

function personMarks(count: 1 | 2): go.Panel {
  const marks = new go.Panel(go.PanelTypes.Horizontal, {
    margin: new go.Margin(0, 4, 0, 4),
    defaultAlignment: go.Spot.Center,
  });
  for (let index = 0; index < count; index += 1) {
    marks.add(
      new go.Shape(go.Figures.Circle, {
        width: 5,
        height: 5,
        fill: COLORS.parentLink,
        strokeWidth: 0,
        margin: new go.Margin(0, 1, 0, 1),
      }),
    );
  }
  return marks;
}

function chip(opts: {
  alignment?: go.Spot;
  visible?: keyof PersonItemData;
  text?: string;
  marks?: 1 | 2;
  action: CardAction;
  onAction: CardHandler;
}): go.Panel {
  const panel = new go.Panel(go.PanelTypes.Auto, {
    alignment: opts.alignment ?? go.Spot.Center,
    margin: new go.Margin(0, 1.5, 0, 1.5),
    cursor: "pointer",
    click: (_event, obj) => {
      const person = obj.findBindingPanel()?.data as PersonItemData | undefined;
      if (person) opts.onAction(person.key, opts.action);
    },
  }).add(
    new go.Shape(go.Figures.RoundedRectangle, {
      parameter1: 9,
      fill: "#ffffff",
      stroke: COLORS.unknown,
      strokeWidth: 1,
      minSize: new go.Size(18, 18),
    }),
    opts.marks
      ? personMarks(opts.marks)
      : new go.TextBlock({
          font: `600 10px ${SANS}`,
          stroke: COLORS.parentLink,
          margin: new go.Margin(0, 4, 0, 4),
          text: opts.text ?? "",
        }),
  );
  if (opts.visible) panel.bind("visible", opts.visible);
  return panel;
}

/** One person card (an item of a couple). Its Shape is the port for links. */
function personCard(onAction: CardHandler): go.Panel {
  return new go.Panel(go.PanelTypes.Spot, { margin: new go.Margin(0, 8, 0, 8) })
    .bind("visible", "shown")
    .bind("margin", "yOffset", (offset: number) => new go.Margin(offset, 8, 0, 8))
    .add(
      new go.Panel(go.PanelTypes.Auto).add(
        new go.Shape(go.Figures.RoundedRectangle, {
          parameter1: 8,
          fill: COLORS.card,
          strokeWidth: 1.2,
          minSize: new go.Size(210, 64),
          fromSpot: go.Spot.Bottom,
          toSpot: go.Spot.Top,
        })
          .bind("portId", "key")
          .bind("stroke", "sex", (sex: PersonItemData["sex"]) => (sex === "unknown" ? COLORS.cardBorder : sexColor(sex))),
        new go.Panel(go.PanelTypes.Horizontal, { margin: new go.Margin(10, 12, 10, 10) }).add(
          new go.Panel(go.PanelTypes.Auto, { margin: new go.Margin(0, 10, 0, 0) }).add(
            new go.Shape(go.Figures.Circle, { width: 30, height: 30, strokeWidth: 0 }).bind("fill", "sex", (sex: PersonItemData["sex"]) => `${sexColor(sex)}22`),
            new go.TextBlock({ font: `600 16px ${SANS}` })
              .bind("text", "sex", sexGlyph)
              .bind("stroke", "sex", sexColor),
          ),
          new go.Panel(go.PanelTypes.Vertical, { alignment: go.Spot.Left, defaultAlignment: go.Spot.Left }).add(
            new go.TextBlock({
              font: `600 13.5px ${SERIF}`,
              stroke: COLORS.ink,
              width: 140,
              maxLines: 2,
              overflow: go.TextOverflow.Ellipsis,
            }).bind("text", "name"),
            new go.TextBlock({ font: `12px ${SANS}`, stroke: COLORS.muted, margin: new go.Margin(2, 0, 0, 0) }).bind("text", "lifespan"),
            new go.TextBlock({ font: `italic 11px ${SANS}`, stroke: COLORS.estimate, margin: new go.Margin(1, 0, 0, 0) })
              .bind("text", "estimateNote")
              .bind("visible", "estimateNote", (note: string) => note !== ""),
          ),
        ),
      ),
      new go.Panel(go.PanelTypes.Horizontal, { alignment: go.Spot.Top })
        .bind("visible", "hasParents")
        .add(
          chip({ marks: 1, action: "parents", onAction }),
          chip({ marks: 2, action: "ancestors", onAction }),
        ),
      chip({ alignment: go.Spot.Left, text: "−", action: "isolate", onAction }),
      chip({
        alignment: go.Spot.Right,
        visible: "hasSiblings",
        text: "↔",
        action: "siblings",
        onAction,
      }),
      new go.Panel(go.PanelTypes.Horizontal, { alignment: go.Spot.Bottom })
        .bind("visible", "hasChildren")
        .add(
          chip({ marks: 1, action: "children", onAction }),
          chip({ marks: 2, action: "descendants", onAction }),
        ),
    );
}

/** A couple (or a person alone): a row of person cards in one node. */
function coupleTemplate(onAction: CardHandler): go.Node {
  return new go.Node(go.PanelTypes.Horizontal, {
    selectable: false,
    // Top-aligned, so in the Absolute layout each card's top margin is its birth-year offset.
    defaultAlignment: go.Spot.Top,
    itemTemplate: personCard(onAction),
  })
    .bind("visible", "shown")
    .bind("itemArray", "members");
}

function unionTemplate(): go.Node {
  return new go.Node(go.PanelTypes.Spot, { selectable: false, locationSpot: go.Spot.Center })
    .bind("visible", "shown")
    .add(
      new go.Shape(go.Figures.Circle, {
        width: 11,
        height: 11,
        fill: COLORS.spouseLink,
        stroke: "#ffffff",
        strokeWidth: 2,
        portId: "",
        fromSpot: go.Spot.Bottom,
        toSpot: go.Spot.Top,
      }),
    );
}

function linkTemplate(category: FamilyLinkData["category"]): go.Link {
  const spouse = category === "spouse";
  return new go.Link({
    // Behind the nodes, so links never cover the expander buttons or swallow clicks.
    layerName: go.LayerNames.Background,
    routing: go.Routing.Orthogonal,
    corner: 8,
    selectable: false,
    fromEndSegmentLength: 18,
    toEndSegmentLength: 18,
  })
    .bind("visible", "shown")
    .add(
      new go.Shape({
        strokeWidth: spouse ? 2 : 1.6,
        stroke: spouse ? COLORS.spouseLink : COLORS.parentLink,
        strokeDashArray: spouse ? [6, 3] : null,
      }),
    );
}

type DiagramControls = { fit: () => void; expandAll: () => void; setLayout: (mode: LayoutMode) => void };

const LAYOUT_MODES = ["generations", "absolute"] as const;

export function FamilyDiagram({ data, onOpenPerson }: { data: RawFamilyData; onOpenPerson?: (id: string) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const openRef = useRef(onOpenPerson);
  openRef.current = onOpenPerson;
  const controls = useRef<DiagramControls | null>(null);
  // This component only renders in the browser (`ssr: false`), so localStorage is there.
  const [layoutMode, setLayoutMode] = useState<LayoutMode>(() => readStored(LAYOUT_KEY, LAYOUT_MODES, "generations"));
  const [controlsOpen, setControlsOpen] = useState(() => readStored(CONTROLS_KEY, ["open", "closed"], "open") === "open");
  const modeRef = useRef(layoutMode);
  modeRef.current = layoutMode;

  useEffect(() => {
    // Browser only: effects never run during SSR, so GoJS can touch the DOM here.
    const element = host.current;
    if (!element) return;

    const family = toGraphLinksModel(data); // RawFamilyData -> typed node/link arrays
    const visible = everyoneOf(family.index);
    let pendingFocus: string | null = null;
    let pendingFit = false;

    const layout = new FamilyLayout({
      direction: 90,
      layerSpacing: 34,
      columnSpacing: 24,
      setsPortSpots: false,
      alignOption: go.LayeredDigraphAlign.All,
      cycleRemoveOption: go.LayeredDigraphCycleRemove.FromLayers,
    });
    layout.mode = modeRef.current;

    const diagram = new go.Diagram(element, {
      layout,
      allowMove: false,
      allowCopy: false,
      allowDelete: false,
      minScale: 0.08,
      maxScale: 2,
      // No edge to the canvas: pan anywhere, in any direction, in both layouts.
      scrollMode: go.ScrollMode.Infinite,
      padding: new go.Margin(80, 100, 160, 140),
      "toolManager.mouseWheelBehavior": go.WheelMode.Zoom,
      // Layout changes (show or hide a branch) animate with the built-in manager.
      "animationManager.duration": 450,
    });

    function applyVisibility(focusKey?: string): void {
      const shown = computeVisibility(family.index, visible);
      pendingFocus = focusKey ?? null;
      diagram.model.commit((model) => {
        for (const node of family.nodeDataArray) {
          if (node.category === "union") model.set(node, "shown", shown.unions.has(node.key));
          else model.set(node, "shown", shown.couples.has(node.key));
        }
        for (const person of family.index.persons.values()) {
          model.set(person, "shown", shown.persons.has(person.key));
        }
        for (const link of family.linkDataArray) {
          model.set(link, "shown", shown.persons.has(link.person) && shown.unions.has(link.union));
        }
        modeData(family.index, layout.mode, setThrough(model));
      }, "toggle branch");
    }

    const onAction: CardHandler = (personKey, action) => {
      applyBranch(visible, family.index, personKey, action);
      applyVisibility(personKey);
    };

    diagram.nodeTemplateMap.add("couple", coupleTemplate(onAction));
    diagram.nodeTemplateMap.add("union", unionTemplate());
    diagram.linkTemplateMap.add("spouse", linkTemplate("spouse"));
    diagram.linkTemplateMap.add("child", linkTemplate("child"));

    modeData(family.index, layout.mode, setPlain);
    diagram.model = new go.GraphLinksModel<FamilyNodeData, FamilyLinkData>(family.nodeDataArray, family.linkDataArray, {
      linkFromPortIdProperty: "fromPort",
      linkToPortIdProperty: "toPort",
    });

    diagram.addDiagramListener("InitialLayoutCompleted", () => diagram.zoomToFit());
    // Double-click a card to open that person in the Edit tab.
    diagram.addDiagramListener("ObjectDoubleClicked", (event) => {
      const panel = (event.subject as go.GraphObject).findBindingPanel();
      const key = (panel?.data as PersonItemData | undefined)?.key;
      if (key && family.index.persons.has(key)) openRef.current?.(key);
    });
    // After a collapse or expand, glide the viewport back to the person who was clicked.
    diagram.addDiagramListener("LayoutCompleted", () => {
      if (pendingFit) {
        pendingFit = false;
        diagram.zoomToFit();
        return;
      }
      if (!pendingFocus) return;
      const node = diagram.findNodeForKey(family.index.coupleOf.get(pendingFocus)?.key ?? pendingFocus);
      pendingFocus = null;
      if (node) diagram.commandHandler.scrollToPart(node);
    });

    controls.current = {
      fit: () => diagram.commandHandler.zoomToFit(),
      expandAll: () => {
        visible.clear();
        for (const id of everyoneOf(family.index)) visible.add(id);
        applyVisibility();
      },
      setLayout: (mode) => {
        if (layout.mode === mode) return;
        layout.mode = mode;
        pendingFit = true;
        diagram.commit((d) => {
          modeData(family.index, mode, setThrough(d.model));
          layout.invalidateLayout();
        }, "change layout");
      },
    };

    return () => {
      controls.current = null;
      diagram.div = null; // detach from the DOM so React can unmount cleanly
    };
  }, [data]);

  useEffect(() => {
    store(LAYOUT_KEY, layoutMode);
    controls.current?.setLayout(layoutMode);
  }, [layoutMode]);

  useEffect(() => {
    store(CONTROLS_KEY, controlsOpen ? "open" : "closed");
  }, [controlsOpen]);

  return (
    <div className="absolute inset-0 overflow-hidden rounded-lg bg-[#faf6ec] ring-1 ring-foreground/10">
      <div ref={host} className="absolute inset-0" />
      {/* Top right: GoJS draws its evaluation notice in the top-left corner, and nothing may cover it. */}
      <div className="absolute right-2 top-2 z-10 flex flex-col items-end gap-1 rounded-lg bg-background/95 p-1 ring-1 ring-foreground/15">
        <div className="flex gap-1">
          <Button size="xs" variant="ghost" onClick={() => controls.current?.fit()}>
            Fit
          </Button>
          <Button size="xs" variant="ghost" onClick={() => controls.current?.expandAll()}>
            Expand all
          </Button>
        </div>
        <div className="flex items-center gap-1 px-1 text-xs text-muted-foreground" role="radiogroup" aria-label="Layout">
          <span>Layout:</span>
          {LAYOUT_MODES.map((mode) => (
            <Button
              key={mode}
              size="xs"
              variant={layoutMode === mode ? "secondary" : "ghost"}
              role="radio"
              aria-checked={layoutMode === mode}
              className={layoutMode === mode ? "ring-1 ring-foreground/20" : undefined}
              onClick={() => setLayoutMode(mode)}
            >
              {mode}
            </Button>
          ))}
        </div>
      </div>
      <ControlsPanel open={controlsOpen} onToggle={() => setControlsOpen((open) => !open)} />
    </div>
  );
}

/** A small copy of a card chip, for the Controls list. */
function ChipIcon({ children, where }: { children: ReactNode; where: string }) {
  return (
    <span className="inline-flex items-center gap-1" aria-hidden="true">
      <span className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full border border-[#8a8577] bg-white px-1 text-[10px] font-semibold text-[#5b5648]">
        {children}
      </span>
      <span className="text-[10px] text-muted-foreground">{where}</span>
    </span>
  );
}

function Dots({ count }: { count: 1 | 2 }) {
  return (
    <span className="inline-flex gap-[2px]">
      {Array.from({ length: count }, (_, index) => (
        <span key={index} className="size-[5px] rounded-full bg-[#5b5648]" />
      ))}
    </span>
  );
}

function Pill({ children }: { children: ReactNode }) {
  return <span className="rounded border border-foreground/20 bg-background px-1 text-[10px] font-medium text-foreground">{children}</span>;
}

/** Each control or mark on its own line, with at most eight words on what it does. */
const CONTROL_ROWS: { icon: ReactNode; text: string }[] = [
  { icon: <Pill>Fit</Pill>, text: "Zoom to show everyone visible" },
  { icon: <Pill>Expand all</Pill>, text: "Show every person again" },
  { icon: <Pill>generations</Pill>, text: "One row per generation, counted from today" },
  { icon: <Pill>absolute</Pill>, text: "Height set by birth year" },
  { icon: <Pill>Drag</Pill>, text: "Move around the tree" },
  { icon: <Pill>Scroll</Pill>, text: "Zoom in and out" },
  { icon: <Pill>Double-click</Pill>, text: "Edit this person" },
  { icon: <ChipIcon where="above"><Dots count={1} /></ChipIcon>, text: "Show or hide this person's parents" },
  { icon: <ChipIcon where="above"><Dots count={2} /></ChipIcon>, text: "Show or hide all direct ancestors" },
  { icon: <ChipIcon where="below"><Dots count={1} /></ChipIcon>, text: "Show or hide spouse and children" },
  { icon: <ChipIcon where="below"><Dots count={2} /></ChipIcon>, text: "Show or hide all descendants and spouses" },
  { icon: <ChipIcon where="right">↔</ChipIcon>, text: "Show or hide brothers and sisters" },
  { icon: <ChipIcon where="left">−</ChipIcon>, text: "Show only this person" },
  {
    icon: (
      <svg width="26" height="6" aria-hidden="true">
        <line x1="0" y1="3" x2="26" y2="3" stroke={COLORS.parentLink} strokeWidth="1.6" />
      </svg>
    ),
    text: "Parent and child",
  },
  {
    icon: (
      <svg width="26" height="6" aria-hidden="true">
        <line x1="0" y1="3" x2="26" y2="3" stroke={COLORS.spouseLink} strokeWidth="2" strokeDasharray="6 3" />
      </svg>
    ),
    text: "Spouses; the gold dot joins them",
  },
  {
    icon: <span className="text-[10px] italic" style={{ color: COLORS.estimate }}>b. c. 1934</span>,
    text: "Birth year estimated from relatives",
  },
];

function ControlsPanel({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  return (
    <div className="absolute bottom-2 left-2 z-10 flex max-h-[calc(100%-6.5rem)] flex-col rounded-lg bg-background/95 text-xs text-muted-foreground ring-1 ring-foreground/15">
      <button
        type="button"
        className="flex items-center gap-1 self-start rounded px-2.5 py-1.5 text-[12px] font-semibold text-foreground hover:bg-foreground/5"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls="tree-controls"
      >
        <span aria-hidden="true" className="inline-block w-3 text-center">
          {open ? "▾" : "▸"}
        </span>
        Controls
      </button>
      {open ? (
        <ul id="tree-controls" className="grid grid-cols-[auto_1fr] items-center gap-x-2.5 gap-y-1 overflow-y-auto px-2.5 pb-2">
          {CONTROL_ROWS.map((row) => (
            <li key={row.text} className="col-span-2 grid grid-cols-subgrid items-center">
              <span className="flex justify-start">{row.icon}</span>
              <span>{row.text}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
