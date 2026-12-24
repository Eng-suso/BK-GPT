import { act, renderHook, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";

import { ReplayEngine } from "./replayEngine";
import { usePlayhead } from "./useReplay";

const replay: ConstructorParameters<typeof ReplayEngine>[0] = {
  schemaVersion: 1,
  meta: { start: "2026-01-05T09:00:00+00:00", durationSec: 400, totalCases: 0, sampledCases: 0, bucketSec: 100 },
  elements: {},
  cases: [],
  series: {
    t: [0, 100, 200, 300, 400],
    byElement: {},
    byResource: {},
    global: { wip: [], queued: [], done: [], throughputPerHour: [], costAccrued: [], avgCycleSec: [] },
  },
  flows: {},
};

it("shows the last position even when the scrubber moves faster than the clock refreshes", async () => {
  const engine = new ReplayEngine(replay);
  const { result } = renderHook(() => usePlayhead(engine));
  act(() => {
    engine.seek(55);
    engine.seek(65);
    engine.seek(80);
  });
  await waitFor(() => expect(result.current).toBe(80));
});
