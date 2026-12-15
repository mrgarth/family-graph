import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyBranch,
  childrenWalk,
  computeVisibility,
  descendantsWalk,
  everyoneOf,
  matrilineOf,
  patrilineOf,
  toGraphLinksModel,
  type RawFamilyData,
} from "./family-model";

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

  it("walks the father line and those wives, not uncles or the wife's siblings", () => {
    const { index } = model();
    assert.deepEqual([...patrilineOf(index, "person")].sort(), ["father", "gf", "gm", "mother"].sort());
    assert.equal(patrilineOf(index, "person").has("uncle"), false);
    assert.equal(patrilineOf(index, "person").has("maternalAunt"), false);
  });

  it("starts from isolate, then female-line adds the mother-walk and those spouses, not uncles", () => {
    const { index } = model();
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "matrilineal");
    const shown = shownOf(visible);
    assert.equal(shown.has("person"), true);
    assert.equal(shown.has("mother"), true);
    assert.equal(shown.has("father"), true);
    assert.equal(shown.has("maternalGm"), true);
    assert.equal(shown.has("maternalGf"), true);
    assert.equal(shown.has("maternalGgm"), true);
    assert.equal(shown.has("maternalGgf"), true);
    assert.equal(shown.has("uncle"), false);
    assert.equal(shown.has("gf"), false);
    assert.equal(shown.has("gm"), false);
    assert.equal(shown.has("fullSib"), false);
  });

  it("then father female-line adds the father's mother-walk; maternal people stay", () => {
    const { index } = model();
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "matrilineal");
    applyBranch(visible, index, "father", "matrilineal");
    const shown = shownOf(visible);
    assert.equal(shown.has("gm"), true);
    assert.equal(shown.has("gf"), true);
    assert.equal(shown.has("mother"), true);
    assert.equal(shown.has("maternalGm"), true);
    assert.equal(shown.has("maternalGf"), true);
    assert.equal(shown.has("uncle"), false);
    assert.equal(shown.has("maternalAunt"), false);
  });

  it("then maternal-grandmother female-line hides only her upstream walk", () => {
    const { index } = model();
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "matrilineal");
    applyBranch(visible, index, "father", "matrilineal");
    applyBranch(visible, index, "maternalGm", "matrilineal");
    const shown = shownOf(visible);
    assert.equal(shown.has("maternalGm"), true);
    assert.equal(shown.has("maternalGf"), true);
    assert.equal(shown.has("maternalGgm"), false);
    assert.equal(shown.has("maternalGgf"), false);
    assert.equal(shown.has("mother"), true);
    assert.equal(shown.has("father"), true);
    assert.equal(shown.has("person"), true);
    assert.equal(shown.has("gm"), true);
  });

  it("sibling click on the maternal grandfather adds then removes only his siblings", () => {
    const { index } = model();
    const visible = new Set(["person"]);
    applyBranch(visible, index, "person", "matrilineal");
    applyBranch(visible, index, "father", "matrilineal");
    applyBranch(visible, index, "maternalGm", "matrilineal");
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

  it("includes the mother's spouse in the female line", () => {
    const { index } = model();
    assert.ok(matrilineOf(index, "person").has("father"));
    assert.ok(matrilineOf(index, "person").has("maternalGf"));
    assert.equal(matrilineOf(index, "person").has("uncle"), false);
  });
});
