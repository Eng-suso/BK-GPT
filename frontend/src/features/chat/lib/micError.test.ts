import { describe, expect, it } from "vitest";

import { micErrorKey } from "./micError";

describe("micErrorKey", () => {
  it("tells a missing microphone apart from a denied one", () => {
    expect(micErrorKey(new DOMException("Requested device not found", "NotFoundError"))).toBe("micMissing");
    expect(micErrorKey(new DOMException("Permission denied", "NotAllowedError"))).toBe("micDenied");
  });

  it("falls back to a neutral message for anything else", () => {
    expect(micErrorKey(new DOMException("Device in use", "NotReadableError"))).toBe("micUnavailable");
    expect(micErrorKey("boom")).toBe("micUnavailable");
  });
});
