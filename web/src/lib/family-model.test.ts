import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  ancestorsWalk,
  applyBranch,
  childrenWalk,
  computeVisibility,
  descendantsWalk,
  everyoneOf,
  parentsWalk,
  toGraphLinksModel,
  type RawFamilyData,
} from "./family-model.ts";

/**
 *   gf ── gm ── maternalAunt (gm's sister)
 *    │
 *    ├── uncle
 *    └── father ── mother ── maternalGm ── maternalGf ── maternalGfSib
 *          │          │            │
 *          ├── halfSib            maternalGgm ── maternalGgf
 *          ├── fullSib
 *          └── person ── spouse
 *                 │
 *                 └── child ── childSpouse
 *                        │
 *                        └── grandchild
 */
const raw: RawFamilyData = [
  { id: "gf", label: "GF", sex: "male", spouses: ["gm"] },
  { id: "gm", label: "GM", sex: "female", spouses: ["gf"], siblings: ["maternalAunt"] },
  { id: "maternalAunt", label: "Maternal aunt", sex: "female", siblings: ["gm"] },
  { id: "uncle", label: "Uncle", sex: "male", father: "gf", mother: "gm" },
  { id: "father", label: "Father", sex: "male", father: "gf", mother: "gm", spouses: ["mother"] },
  { id: "mother", label: "Mother", sex: "female", mother: "maternalGm", spouses: ["father"] },
  { id: "maternalGm", label: "Maternal GM", sex: "female", mother: "maternalGgm", spouses: ["maternalGf"] },
  { id: "maternalGf", label: "Maternal GF", sex: "male", father: "maternalGfParent", spouses: ["maternalGm"] },
  { id: "maternalGfParent", label: "Maternal GF parent", sex: "male" },
  { id: "maternalGfSib", label: "Maternal GF sibling", sex: "male", father: "maternalGfParent" },
  { id: "maternalGgm", label: "Maternal GGM", sex: "female", spouses: ["maternalGgf"] },
  { id: "maternalGgf", label: "Maternal GGF", sex: "male", spouses: ["maternalGgm"] },
  { id: "fullSib", label: "Full sibling", sex: "female", father: "father", mother: "mother" },
  { id: "halfSib", label: "Half sibling", sex: "male", father: "father" },
  { id: "person", label: "Person", sex: "male", father: "father", mother: "mother", spouses: ["spouse"] },
  { id: "spouse", label: "Spouse", sex: "female", spouses: ["person"] },
  { id: "child", label: "Child", sex: "female", father: "person", mother: "spouse", spouses: ["childSpouse"] },
  { id: "childSpouse", label: "Child spouse", sex: "male", spouses: ["child"] },
  { id: "grandchild", label: "Grandchild", sex: "male", father: "child", mother: "childSpouse" },
];

function model() {
  return toGraphLinksModel(raw);
}

function shownOf(visible: ReadonlySet<string>) {
  return computeVisibility(model().index, visible).persons;
}

describe("family-model visibility", () => {
  it("shows everyone by default", () => {
    const { index } = model();
    assert.deepEqual(shownOf(everyoneOf(index)), everyoneOf(index));
  });

  it("one dot above a card is the two parents only", () => {
    const { index } = model();
    assert.deepEqual([...parentsWalk(index, "person")].sort(), ["father", "mother"]);
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "parents");
    assert.deepEqual([...shownOf(visible)].sort(), ["father", "mother", "person"]);
    applyBranch(visible, index, "person", "parents");
    assert.deepEqual([...shownOf(visible)], ["person"]);
  });

  it("two dots above a card are every direct ancestor, no siblings or collaterals", () => {
    const { index } = model();
    assert.deepEqual(
      [...ancestorsWalk(index, "person")].sort(),
      ["father", "gf", "gm", "maternalGgm", "maternalGm", "mother"].sort(),
    );
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "ancestors");
    const shown = shownOf(visible);
    // The maternal grandfather is the grandmother's spouse, not a recorded parent of the mother.
    const notAncestors = ["uncle", "maternalAunt", "maternalGf", "maternalGfSib", "fullSib", "halfSib", "spouse", "maternalGgf"];
    for (const other of notAncestors) assert.equal(shown.has(other), false, other);
    assert.equal(shown.has("maternalGgm"), true);
  });

  it("ancestors toggle off when both parents are already shown", () => {
    const { index } = model();
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "parents");
    applyBranch(visible, index, "person", "ancestors");
    assert.deepEqual([...shownOf(visible)], ["person"]);
    applyBranch(visible, index, "person", "ancestors");
    assert.equal(shownOf(visible).has("maternalGgm"), true);
  });

  it("an ancestor's two dots hide only that person's ancestors", () => {
    const { index } = model();
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "ancestors");
    applyBranch(visible, index, "maternalGm", "ancestors");
    const shown = shownOf(visible);
    assert.equal(shown.has("maternalGm"), true);
    assert.equal(shown.has("maternalGgm"), false);
    assert.equal(shown.has("gf"), true);
  });

  it("sibling click on the maternal grandfather adds then removes only his siblings", () => {
    const { index } = model();
    const visible = new Set(["person", "maternalGf"]);
    applyBranch(visible, index, "person", "ancestors");
    applyBranch(visible, index, "maternalGf", "siblings");
    assert.equal(shownOf(visible).has("maternalGfSib"), true);
    assert.equal(shownOf(visible).has("maternalGf"), true);
    assert.equal(shownOf(visible).has("fullSib"), false);
    applyBranch(visible, index, "maternalGf", "siblings");
    assert.equal(shownOf(visible).has("maternalGfSib"), false);
    assert.equal(shownOf(visible).has("maternalGf"), true);
  });

  it("isolate then expand-all restores everyone", () => {
    const { index } = model();
    const visible = everyoneOf(index);
    applyBranch(visible, index, "person", "isolate");
    assert.deepEqual([...shownOf(visible)], ["person"]);
    visible.clear();
    for (const id of everyoneOf(index)) visible.add(id);
    assert.deepEqual(shownOf(visible), everyoneOf(index));
  });

  it("isolate then siblings shows only that person and their siblings", () => {
    const { index } = model();
    const visible = everyoneOf(index);
    applyBranch(visible, index, "person", "isolate");
    applyBranch(visible, index, "person", "siblings");
    assert.deepEqual([...shownOf(visible)].sort(), ["fullSib", "halfSib", "person"]);
  });

  it("children walk is the spouse and immediate children, not their spouses", () => {
    const { index } = model();
    assert.deepEqual([...childrenWalk(index, "person")].sort(), ["child", "spouse"]);
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "children");
    const shown = shownOf(visible);
    assert.equal(shown.has("spouse"), true);
    assert.equal(shown.has("child"), true);
    assert.equal(shown.has("childSpouse"), false);
    assert.equal(shown.has("grandchild"), false);
  });

  it("descendants walk includes spouses of descendants", () => {
    const { index } = model();
    assert.deepEqual([...descendantsWalk(index, "person")].sort(), ["child", "childSpouse", "grandchild", "spouse"]);
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "descendants");
    const shown = shownOf(visible);
    assert.equal(shown.has("spouse"), true);
    assert.equal(shown.has("child"), true);
    assert.equal(shown.has("childSpouse"), true);
    assert.equal(shown.has("grandchild"), true);
    applyBranch(visible, index, "person", "descendants");
    assert.deepEqual([...shownOf(visible)], ["person"]);
  });

  it("parents and children are in adjacent generation bands; spouses share one", () => {
    const { index } = model();
    const band = (id: string) => index.persons.get(id)!.generation;
    assert.equal(band("father"), band("person") - 1);
    assert.equal(band("gf"), band("person") - 2);
    assert.equal(band("spouse"), band("person"));
    assert.equal(band("maternalGgm"), band("maternalGgf"));
  });
});
