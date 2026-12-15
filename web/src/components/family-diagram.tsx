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
 */

import * as go from "gojs";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  applyBranch,
  computeVisibility,
  everyoneOf,
  toGraphLinksModel,
  type CardAction,
  type FamilyLinkData,
  type FamilyNodeData,
  type PersonItemData,
  type RawFamilyData,
} from "@/lib/family-model";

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
          ),
        ),
      ),
      new go.Panel(go.PanelTypes.Horizontal, { alignment: go.Spot.Top }).add(
        chip({ visible: "hasFather", text: "♂", action: "patrilineal", onAction }),
        chip({ visible: "hasMother", text: "♀", action: "matrilineal", onAction }),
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

export function FamilyDiagram({ data, onOpenPerson }: { data: RawFamilyData; onOpenPerson?: (id: string) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const openRef = useRef(onOpenPerson);
  openRef.current = onOpenPerson;
  const controls = useRef<{ fit: () => void; expandAll: () => void } | null>(null);
  const [legendOpen, setLegendOpen] = useState(true);

  useEffect(() => {
    // Browser only: effects never run during SSR, so GoJS can touch the DOM here.
    const element = host.current;
    if (!element) return;

    const family = toGraphLinksModel(data); // RawFamilyData -> typed node/link arrays
    const visible = everyoneOf(family.index);
    let pendingFocus: string | null = null;

    const diagram = new go.Diagram(element, {
      layout: new GenerationLayout({
        direction: 90,
        layerSpacing: 34,
        columnSpacing: 24,
        setsPortSpots: false,
        alignOption: go.LayeredDigraphAlign.All,
        cycleRemoveOption: go.LayeredDigraphCycleRemove.FromLayers,
      }),
      allowMove: false,
      allowCopy: false,
      allowDelete: false,
      minScale: 0.08,
      maxScale: 2,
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
    };

    return () => {
      controls.current = null;
      diagram.div = null; // detach from the DOM so React can unmount cleanly
    };
  }, [data]);

  return (
    <div className="absolute inset-0 overflow-hidden rounded-lg bg-[#faf6ec] ring-1 ring-foreground/10">
      <div ref={host} className="absolute inset-0" />
      <div className="absolute left-2 top-2 z-10 flex gap-1 rounded-lg bg-background/95 p-1 ring-1 ring-foreground/15">
        <Button size="xs" variant="ghost" onClick={() => controls.current?.fit()}>
          Fit
        </Button>
        <Button size="xs" variant="ghost" onClick={() => controls.current?.expandAll()}>
          Expand all
        </Button>
      </div>
      {legendOpen ? (
        <div className="absolute bottom-2 left-2 z-10 flex flex-col gap-1 rounded-lg bg-background/95 px-2.5 py-2 text-xs text-muted-foreground ring-1 ring-foreground/15">
          <button
            type="button"
            className="self-start rounded px-1 py-0.5 text-[11px] font-medium text-foreground hover:bg-foreground/5"
            onClick={() => setLegendOpen(false)}
            aria-expanded="true"
          >
            Legend
          </button>
          <span className="flex items-center gap-2">
            <svg width="26" height="6" aria-hidden="true">
              <line x1="0" y1="3" x2="26" y2="3" stroke={COLORS.parentLink} strokeWidth="1.6" />
            </svg>
            Parent and child
          </span>
          <span className="flex items-center gap-2">
            <svg width="26" height="6" aria-hidden="true">
              <line x1="0" y1="3" x2="26" y2="3" stroke={COLORS.spouseLink} strokeWidth="2" strokeDasharray="6 3" />
            </svg>
            Spouses (dot joins the couple)
          </span>
          <span>♂ ♀ male or female line · ↔ siblings · − isolate · dots children or descendants</span>
        </div>
      ) : (
        <button
          type="button"
          className="absolute bottom-2 left-2 z-10 rounded-lg bg-background/95 px-2.5 py-1 text-xs font-medium text-foreground ring-1 ring-foreground/15 hover:bg-background"
          onClick={() => setLegendOpen(true)}
          aria-expanded="false"
        >
          Legend
        </button>
      )}
    </div>
  );
}
