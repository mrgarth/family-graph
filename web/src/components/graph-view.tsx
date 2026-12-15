"use client";

import cytoscape from "cytoscape";
import { useEffect, useRef } from "react";
import { layoutFamily, nodeBox, type FamilyPosition } from "@/lib/family-layout";
import type { GraphEdge, GraphNode } from "@/lib/results";

type GraphViewProps = {
  nodes: GraphNode[];
  edges: GraphEdge[];
  onSelect?: (label: string) => void;
};

export function GraphView({ nodes, edges, onSelect }: GraphViewProps) {
  const host = useRef<HTMLDivElement>(null);
  const selectRef = useRef(onSelect);
  selectRef.current = onSelect;
  const signature = JSON.stringify({ nodes, edges });

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const parsed = JSON.parse(signature) as { nodes: GraphNode[]; edges: GraphEdge[] };
    const positions: Map<string, FamilyPosition> = layoutFamily(parsed.nodes, parsed.edges);
    const cy = cytoscape({
      container: element,
      elements: [
        ...parsed.nodes.map((node) => {
          const box = nodeBox(node.label);
          return { data: { id: node.id, label: node.label, w: box.w, h: box.h } };
        }),
        ...parsed.edges.map((edge) => ({ data: edge })),
      ],
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "font-size": 13,
            "font-family": "Source Serif 4, Georgia, serif",
            "text-wrap": "wrap",
            "text-max-width": "152px",
            "text-valign": "center",
            "text-halign": "center",
            color: "#1c1915",
            "background-color": "#f7f1e4",
            "border-width": 1.5,
            "border-color": "#1f4d3a",
            shape: "round-rectangle",
            width: "data(w)",
            height: "data(h)",
            padding: "8px",
          },
        },
        {
          selector: "edge",
          style: {
            label: "data(label)",
            "font-size": 11,
            "font-family": "Source Sans 3, sans-serif",
            color: "#5c564c",
            "text-background-color": "#f4efe4",
            "text-background-opacity": 1,
            "text-background-padding": "2px",
            "curve-style": "bezier",
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.8,
            "line-color": "#8d8374",
            "target-arrow-color": "#8d8374",
            width: 1.4,
          },
        },
        {
          selector: "node:selected",
          style: {
            "background-color": "#e4f0e8",
            "border-width": 2.5,
          },
        },
      ],
      layout: {
        name: "preset",
        fit: false,
        padding: 16,
        // Runtime passes the node element. The published type says the id string.
        positions: (node: cytoscape.NodeSingular) => positions.get(node.id()) ?? { x: 0, y: 0 },
      } as cytoscape.LayoutOptions,
      // A drag that starts on a name should pan. Nodes are grabbable by default, and a
      // grabbable node is not pannable, so that drag moved the person instead of the tree.
      autoungrabify: true,
      boxSelectionEnabled: false,
      wheelSensitivity: 0.3,
      minZoom: 0.2,
      maxZoom: 2.5,
    });

    cy.nodes().panify();

    let framed = false;
    const frame = () => {
      cy.resize();
      if (framed) return;
      if (element.clientWidth < 40 || element.clientHeight < 40) return;
      // Readable names, not a fit of the whole cone. Show the latest person and their parents.
      cy.zoom(1);
      const maxY = cy.nodes().max((node) => node.position("y")).value;
      const bottom =
        maxY === undefined
          ? cy.collection()
          : cy.nodes().filter((node) => Math.abs(node.position("y") - maxY) < 0.5);
      const focus = bottom.union(bottom.incomers("node"));
      if (focus.length > 0) cy.center(focus);
      cy.zoom(1);
      framed = true;
    };
    frame();
    const observer = new ResizeObserver(frame);
    observer.observe(element);

    cy.on("tap", "node", (event) => {
      const label = event.target.data("label") as string;
      if (label) selectRef.current?.(label);
    });
    return () => {
      observer.disconnect();
      cy.destroy();
    };
  }, [signature]);

  return <div ref={host} className="h-full min-h-[16rem] w-full touch-none" />;
}
