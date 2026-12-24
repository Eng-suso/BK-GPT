import { describe, expect, it } from "vitest";

import { groupKey, itemKey, LANE, layoutBoard, minimumGroup, newestScopes, placeLabel, routeLink, type Box } from "./boardLayout";

const groups = [{ id: "acquisti" }, { id: "logistica" }, { id: "vendite" }];
const items = [
  ...["a", "b", "c", "d", "e"].map((id) => ({ key: itemKey("acquisti", id), groupId: "acquisti" })),
  { key: itemKey("logistica", "f"), groupId: "logistica" },
];
const links = [{ from: groupKey("acquisti"), to: groupKey("logistica"), label: "Ordine" }];

const overlap = (a: Box, b: Box) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const contains = (outer: Box, inner: Box) =>
  inner.x >= outer.x && inner.y >= outer.y && inner.x + inner.w <= outer.x + outer.w && inner.y + inner.h <= outer.y + outer.h;

function expectNoOverlap(boxes: Box[]) {
  boxes.forEach((a, index) => boxes.slice(index + 1).forEach((b) => expect(overlap(a, b)).toBe(false)));
}

describe("layoutBoard", () => {
  it.each([360, 1100])("does not cover anything at width %i", (width) => {
    const boxes = layoutBoard({ groups, items, links, width });
    expectNoOverlap(groups.map((group) => boxes[groupKey(group.id)]));
    expectNoOverlap(items.map((item) => boxes[item.key]));
    for (const item of items) expect(contains(boxes[groupKey(item.groupId)], boxes[item.key])).toBe(true);
  });

  it("keeps the places the consultant chose and puts newcomers clear of them", () => {
    const saved = {
      [groupKey("acquisti")]: { x: 500, y: 90, w: 700, h: 600 },
      [itemKey("acquisti", "a")]: { x: 620, y: 300, w: 232, h: 72 },
    };
    const boxes = layoutBoard({ groups, items, links, saved, width: 1100 });
    expect(boxes[groupKey("acquisti")]).toEqual(saved[groupKey("acquisti")]);
    expect(boxes[itemKey("acquisti", "a")]).toEqual(saved[itemKey("acquisti", "a")]);
    expectNoOverlap(groups.map((group) => boxes[groupKey(group.id)]));
    expectNoOverlap(items.map((item) => boxes[item.key]));
  });

  it("grows a saved group that no longer holds its processes", () => {
    const key = itemKey("logistica", "f");
    const boxes = layoutBoard({
      groups,
      items,
      links: [],
      saved: { [groupKey("logistica")]: { x: 0, y: 0, w: 260, h: 80 }, [key]: { x: 300, y: 200, w: 232, h: 72 } },
      width: 1100,
    });
    expect(contains(boxes[groupKey("logistica")], boxes[key])).toBe(true);
  });

  it("does not let a group become smaller than what it holds", () => {
    expect(minimumGroup({ x: 0, y: 0 }, [{ x: 100, y: 100, w: 232, h: 72 }])).toEqual({ w: 346, h: 186 });
  });
});

describe("links", () => {
  const from = { x: 0, y: 0, w: 100, h: 50 };

  it("leaves from the side that faces the other box", () => {
    expect(routeLink(from, { x: 300, y: 0, w: 100, h: 50 }).path).toMatch(/^M100,25 .* 300,25$/u);
    expect(routeLink({ x: 300, y: 0, w: 100, h: 50 }, from).path).toMatch(/^M300,25 .* 100,25$/u);
    expect(routeLink(from, { x: 0, y: 200, w: 100, h: 50 }).path).toMatch(/^M50,50 .* 50,200$/u);
  });

  it("goes around a box standing in between", () => {
    const to = { x: 0, y: 200, w: 100, h: 50 };
    const middle = { x: 0, y: 100, w: 100, h: 50 };
    const route = routeLink(from, to, [middle]);
    expect(overlap(placeLabel(route, "Merce", [middle]), middle)).toBe(false);
    expect(route.at(0.5).x).toBeGreaterThan(middle.x + middle.w);
  });

  it("puts who delivers above who receives", () => {
    const pair = ["riceve", "consegna"].map((id) => ({ key: itemKey("acquisti", id), groupId: "acquisti" }));
    const boxes = layoutBoard({ groups, items: pair, links: [{ from: pair[1].key, to: pair[0].key, label: "Ordine" }], width: 900 });
    expect(boxes[pair[1].key].y).toBeLessThan(boxes[pair[0].key].y);
  });

  it("keeps two names on the same path apart", () => {
    const route = routeLink(from, { x: 400, y: 0, w: 100, h: 50 });
    const first = placeLabel(route, "Ordine", []);
    expect(overlap(first, placeLabel(route, "Merce", [first]))).toBe(false);
  });

  it("draws a return without letting it decide who comes first", () => {
    const row = ["c", "a", "b"].map((id) => ({ key: itemKey(null, id), groupId: null }));
    const [c, a, b] = row.map((item) => item.key);
    const links = [{ from: a, to: b, label: "" }, { from: b, to: c, label: "" }, { from: c, to: a, label: "", back: true }, { from: b, to: a, label: "", back: true }];
    const boxes = layoutBoard({ groups: [], items: row, links, width: 1100 });
    expect(boxes[a].x).toBeLessThan(boxes[b].x);
    expect(boxes[b].x).toBeLessThan(boxes[c].x);
  });

  it("keeps the way there and the way back apart", () => {
    for (const other of [{ x: 400, y: 0, w: 100, h: 50 }, { x: 0, y: 400, w: 100, h: 50 }]) {
      const [there, back] = [routeLink(from, other, [], -LANE).at(0.5), routeLink(other, from, [], LANE).at(0.5)];
      expect(Math.hypot(there.x - back.x, there.y - back.y)).toBeCloseTo(LANE * 2);
    }
  });

  describe("with a chain longer than the view", () => {
    const row = ["a", "b", "c", "d", "e", "f"].map((id) => ({ key: itemKey(null, id), groupId: null }));
    const keys = row.map((item) => item.key);
    const chain = keys.slice(1).map((key, index) => ({ from: keys[index], to: key, label: "", quiet: true }));

    it("turns to a second row, next to where the first one ends", () => {
      const boxes = layoutBoard({ groups: [], items: row, links: chain, width: 1100 });
      const [a, b, c, d, e, f] = keys.map((key) => boxes[key]);
      expect(Math.max(...keys.map((key) => boxes[key].x + boxes[key].w))).toBeLessThanOrEqual(1100);
      expect(a.x < b.x && b.x < c.x && a.y === c.y).toBe(true);
      expect(d.x === c.x && d.y > c.y).toBe(true);
      expect(f.x < e.x && e.x < d.x).toBe(true);
    });

    it("stays in one column on a phone", () => {
      const across = [...chain, { from: keys[0], to: keys[2], label: "", quiet: true }, { from: keys[0], to: keys[4], label: "", quiet: true }];
      const boxes = layoutBoard({ groups: [], items: row, links: across, width: 400 });
      expect(Math.max(...keys.map((key) => boxes[key].x + boxes[key].w))).toBeLessThanOrEqual(400);
      expect(keys.every((key, index) => !index || boxes[key].y > boxes[keys[index - 1]].y)).toBe(true);
    });
  });

  it("goes over a box on the same row, and between two rows", () => {
    const [one, two, three] = [0, 200, 400].map((x) => ({ x, y: 100, w: 100, h: 50 }));
    expect(routeLink(one, three, [two]).at(0.5).y).toBeLessThan(two.y);
    expect(routeLink(three, one, [two]).at(0.5).y).toBeGreaterThan(two.y + two.h);
    const below = { x: 400, y: 260, w: 100, h: 50 };
    const middle = routeLink(one, below, [two, { ...two, y: 260 }]).at(0.5).y;
    expect(middle > 150 && middle < 260).toBe(true);
  });
});

describe("newestScopes", () => {
  const box = { x: 0, y: 0, w: 200, h: 60 };
  const of = (...keys: string[]) => Object.fromEntries(keys.map((key) => [key, box]));

  it("drops whole maps, the least recent first, and only as many as needed", () => {
    const boxes = of("i:old|a", "i:old|b", "i:kept|a", "i:kept|b", "i:now|a");
    expect(Object.keys(newestScopes(boxes, 5))).toHaveLength(5);
    expect(Object.keys(newestScopes(boxes, 4))).toEqual(["i:kept|a", "i:kept|b", "i:now|a"]);
  });

  it("never drops the map being arranged", () => {
    expect(Object.keys(newestScopes(of("i:now|a", "i:now|b"), 1))).toEqual(["i:now|a", "i:now|b"]);
  });
});
