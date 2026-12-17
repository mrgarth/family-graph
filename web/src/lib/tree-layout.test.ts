import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  GENERATION_YEARS,
  PIXELS_PER_YEAR,
  bandForYear,
  estimateBirthYears,
  generationBands,
  resolveOverlaps,
  UNION_DROP,
  unionDotPositions,
  yForYear,
  type LineagePerson,
} from "./tree-layout.ts";

type Row = { id: string; year?: number; parents?: string[]; spouses?: string[] };
const people = (rows: Row[]): LineagePerson[] =>
  rows.map((row) => ({ id: row.id, year: row.year, parents: row.parents ?? [], spouses: row.spouses ?? [] }));

/**
 * A long line (the "Oak" family, six generations above the groom) marries a
 * short one (the "Birch" family, two generations above the bride). The
 * bride's brother has no descendants. Counted down from the oldest ancestor
 * in each line, the brother would sit level with Oaks born about a century
 * earlier; counted up from the present he sits with his sister.
 */
const twoLines = people([
  { id: "oak1", year: 1790, spouses: ["oak1w"] },
  { id: "oak1w", spouses: ["oak1"] },
  { id: "oak2", year: 1820, parents: ["oak1", "oak1w"] },
  { id: "oak3", year: 1850, parents: ["oak2"] },
  { id: "oak4", year: 1880, parents: ["oak3"] },
  { id: "oak5", year: 1917, parents: ["oak4"] },
  { id: "groom", year: 1948, parents: ["oak5"], spouses: ["bride"] },
  { id: "birchFather", parents: ["birchGrandfather"], spouses: ["birchMother"] },
  { id: "birchMother", spouses: ["birchFather"] },
  { id: "birchGrandfather" },
  { id: "bride", year: 1948, parents: ["birchFather", "birchMother"], spouses: ["groom"] },
  { id: "brother", year: 1952, parents: ["birchFather", "birchMother"] },
  { id: "son", year: 1978, parents: ["groom", "bride"] },
  { id: "grandchild", year: 2012, parents: ["son"] },
]);

describe("generation bands", () => {
  it("anchors band 0 at people born 2010-2030 and counts up through parents", () => {
    const band = generationBands(twoLines);
    assert.equal(band.get("grandchild"), 0);
    assert.equal(band.get("son"), -1);
    assert.equal(band.get("groom"), -2);
    assert.equal(band.get("oak1"), -7);
  });

  it("puts a bride's brother in the groom's band, not up with the long line's elders", () => {
    const band = generationBands(twoLines);
    assert.equal(band.get("bride"), band.get("groom"));
    assert.equal(band.get("brother"), band.get("groom"));
    assert.equal(band.get("birchFather"), band.get("oak5"));
    assert.equal(band.get("birchGrandfather"), band.get("oak4"));
  });

  it("gives spouses the same band", () => {
    const band = generationBands(twoLines);
    assert.equal(band.get("oak1w"), band.get("oak1"));
    assert.equal(band.get("birchMother"), band.get("birchFather"));
  });

  it("falls back to birth year for a family with nobody born 2010-2030", () => {
    const band = generationBands(
      people([
        { id: "a", year: 1900, spouses: ["b"] },
        { id: "b", spouses: ["a"] },
        { id: "c", year: 1930, parents: ["a", "b"] },
      ]),
    );
    assert.equal(band.get("c"), bandForYear(1930));
    assert.equal(band.get("a"), band.get("c")! - 1);
    assert.equal(band.get("b"), band.get("a"));
  });

  it("uses birth year for someone with no relatives, and 0 with no year either", () => {
    const band = generationBands(people([{ id: "loner", year: 1950 }, { id: "unknown" }]));
    assert.equal(band.get("loner"), bandForYear(1950));
    assert.equal(band.get("unknown"), 0);
  });

  it("keeps every child below their parents even with inconsistent dates", () => {
    // An aunt born in the anchor years and her nephew both seed band 0.
    const band = generationBands(
      people([
        { id: "gp" },
        { id: "parent", parents: ["gp"] },
        { id: "aunt", year: 2011, parents: ["gp"] },
        { id: "nephew", year: 2029, parents: ["parent"] },
        { id: "auntChild", parents: ["aunt"] },
      ]),
    );
    assert.ok(band.get("parent")! > band.get("gp")!);
    assert.ok(band.get("nephew")! > band.get("parent")!);
    assert.ok(band.get("aunt")! > band.get("gp")!);
    assert.ok(band.get("auntChild")! > band.get("aunt")!);
  });

  it("survives a cycle in bad data", () => {
    const band = generationBands(people([{ id: "a", parents: ["b"] }, { id: "b", parents: ["a"] }]));
    assert.equal(band.size, 2);
  });

  it("maps years to bands around the present", () => {
    assert.equal(bandForYear(2010), 0);
    assert.equal(bandForYear(2030), 0);
    assert.equal(bandForYear(1990), -1);
    assert.equal(bandForYear(1962), -2);
  });
});

describe("estimated birth years", () => {
  it("keeps recorded years and marks guesses from the nearest relative", () => {
    const years = estimateBirthYears(twoLines);
    assert.deepEqual(years.get("bride"), { year: 1948, estimated: false });
    // Parents of a child born 1948: earliest child minus one generation.
    assert.deepEqual(years.get("birchFather"), { year: 1948 - GENERATION_YEARS, estimated: true });
    // Spouse with no children of their own recorded: from the children they share.
    assert.deepEqual(years.get("birchMother"), { year: 1948 - GENERATION_YEARS, estimated: true });
    // Two steps up from a dated grandchild.
    assert.deepEqual(years.get("birchGrandfather"), { year: 1948 - 2 * GENERATION_YEARS, estimated: true });
    assert.deepEqual(years.get("oak1w"), { year: 1820 - GENERATION_YEARS, estimated: true });
  });

  it("uses a spouse's year when there are no dated children or parents", () => {
    const years = estimateBirthYears(people([{ id: "a", year: 1900, spouses: ["b"] }, { id: "b", spouses: ["a"] }]));
    assert.deepEqual(years.get("b"), { year: 1900, estimated: true });
  });

  it("estimates a child from the latest parent", () => {
    const years = estimateBirthYears(people([{ id: "p", year: 1900 }, { id: "c", parents: ["p"] }]));
    assert.deepEqual(years.get("c"), { year: 1900 + GENERATION_YEARS, estimated: true });
  });

  it("gives someone with no dated relatives the middle of their band", () => {
    const years = estimateBirthYears(people([{ id: "x" }]));
    assert.deepEqual(years.get("x"), { year: 2020, estimated: true });
  });
});

describe("absolute positions", () => {
  it("uses a fixed number of pixels per year", () => {
    assert.equal(yForYear(1950) - yForYear(1900), 50 * PIXELS_PER_YEAR);
    assert.ok(yForYear(1850) < yForYear(1950), "older is higher");
  });

  it("is the same height for the same year whatever else is drawn", () => {
    assert.equal(yForYear(1948), yForYear(1948));
    assert.equal(yForYear(2000), 0);
  });
});

describe("overlap resolution", () => {
  it("leaves boxes that do not overlap alone", () => {
    const xs = resolveOverlaps([
      { key: "a", x: 0, y: 0, w: 100, h: 50 },
      { key: "b", x: 200, y: 0, w: 100, h: 50 },
      { key: "c", x: 0, y: 200, w: 100, h: 50 },
    ]);
    assert.deepEqual([...xs.values()], [0, 200, 0]);
  });

  it("moves the lower box right of the higher one", () => {
    const xs = resolveOverlaps(
      [
        { key: "low", x: 10, y: 30, w: 100, h: 50 },
        { key: "high", x: 0, y: 0, w: 100, h: 50 },
      ],
      20,
    );
    assert.equal(xs.get("high"), 0);
    assert.equal(xs.get("low"), 120);
  });

  it("keeps moving until clear of every placed box", () => {
    const xs = resolveOverlaps(
      [
        { key: "a", x: 0, y: 0, w: 100, h: 50 },
        { key: "b", x: 120, y: 10, w: 100, h: 50 },
        { key: "c", x: 50, y: 20, w: 100, h: 50 },
      ],
      20,
    );
    assert.equal(xs.get("c"), 240);
  });
});

describe("union dots (absolute layout)", () => {
  // A card 212 x 65 at (8, 9) inside its couple node, as drawn.
  const card = { x: 8, y: 9, w: 212, h: 65 };

  it("puts a one-parent family's dot under that parent and above the child", () => {
    // Regression: a father born 1684 with one recorded child born 1713. After
    // switching layouts the dot was placed from the father's old position,
    // below his son, so the son's link looped back into his own card.
    const father = { x: 100, y: yForYear(1684) - card.y };
    const son = { x: 100, y: yForYear(1713) - card.y };
    const dots = unionDotPositions(new Map([["father", father]]), [{ couple: "father", union: "u:father", ...card }]);
    const dot = dots.get("u:father")!;
    assert.equal(dot.x, father.x + card.x + card.w / 2);
    assert.equal(dot.y, yForYear(1684) + card.h + UNION_DROP);
    assert.ok(dot.y < son.y + card.y, "dot is above the son's card");
  });

  it("depends only on where couples are going, not where they were", () => {
    const ports = [{ couple: "c", union: "u", ...card }];
    const before = unionDotPositions(new Map([["c", { x: 0, y: 900 }]]), ports).get("u")!;
    const after = unionDotPositions(new Map([["c", { x: 0, y: -1700 }]]), ports).get("u")!;
    assert.equal(before.y - after.y, 2600);
  });

  it("centres a couple's dot between both cards, below the lower one", () => {
    // The wife's card is 96 px lower (born 16 years later).
    const dots = unionDotPositions(new Map([["c", { x: 0, y: 0 }]]), [
      { couple: "c", union: "u", ...card },
      { couple: "c", union: "u", ...card, x: 240, y: card.y + 96 },
    ]);
    assert.deepEqual(dots.get("u"), { x: (8 + 106 + 240 + 106) / 2, y: card.y + 96 + card.h + UNION_DROP });
  });

  it("skips ports whose couple is not placed", () => {
    assert.equal(unionDotPositions(new Map(), [{ couple: "gone", union: "u", ...card }]).size, 0);
  });
});
