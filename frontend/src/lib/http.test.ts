import { afterEach, describe, expect, it, vi } from "vitest";

import { HttpError, http, httpBlob, httpErrorMessage, httpList, httpStream } from "./http";

function jsonResponse(body: unknown, init: ResponseInit = {}) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
    ...init,
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("http", () => {
  it("returns the parsed JSON body on success", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse({ ok: true }));

    await expect(http("/thing")).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("throws HttpError carrying status and parsed body on a non-2xx response", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "nope" }, { status: 422, statusText: "Unprocessable" }),
    );

    const error = await http("/thing").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(HttpError);
    expect((error as HttpError).status).toBe(422);
    expect((error as HttpError).body).toEqual({ detail: "nope" });
  });

  it("reads an error that arrives after a long wait like any other", async () => {
    const body = { ok: false, error: { message: "Il file ha troppi eventi." }, late_status: 415 };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(`   ${JSON.stringify(body)}`, { status: 200 }));

    const error = await http("/thing").catch((e: unknown) => e);
    expect((error as HttpError).status).toBe(415);
    expect(httpErrorMessage(error, "")).toBe("Il file ha troppi eventi.");
  });

  it("sends a JSON body with a Content-Type header", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(null, { status: 204 }));

    await http("/thing", { method: "POST", body: { a: 1 } });

    const [, init] = fetchMock.mock.calls[0];
    expect(init?.body).toBe(JSON.stringify({ a: 1 }));
    expect(new Headers(init?.headers).get("Content-Type")).toBe(
      "application/json",
    );
  });

  it("passes FormData through untouched, without forcing a JSON Content-Type", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse({ text: "hi" }));
    const form = new FormData();
    form.append("file", new Blob(["x"]), "a.wav");

    await http("/audio", { method: "POST", body: form });

    const [, init] = fetchMock.mock.calls[0];
    expect(init?.body).toBeInstanceOf(FormData);
    expect(new Headers(init?.headers).has("Content-Type")).toBe(false);
  });

  it("never sends an admin key, even if the page exposes one", async () => {
    vi.stubGlobal("DELIR_ADMIN_TOKEN", "secret-admin");
    vi.stubEnv("VITE_DELIR_ADMIN_TOKEN", "secret-admin");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(null, { status: 204 }));

    await http("/thing", { method: "DELETE" });

    const [, init] = fetchMock.mock.calls[0];
    expect([...new Headers(init?.headers).values()]).not.toContain("secret-admin");
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });
});

describe("httpStream", () => {
  it("resolves with the raw Response so the caller can read the body", async () => {
    const streamed = new Response("a\nb\n", { status: 200 });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(streamed);

    const res = await httpStream("/stream", { method: "POST", body: {} });
    expect(res).toBe(streamed);
    expect(res.body).not.toBeNull();
  });

  it("throws HttpError on a non-2xx response", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "boom" }, { status: 500, statusText: "err" }),
    );

    await expect(httpStream("/stream")).rejects.toBeInstanceOf(HttpError);
  });
});

describe("httpBlob", () => {
  it("downloads binary content through the authenticated request path", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("originale"));
    const blob = await httpBlob("/source/original");
    expect(await blob.text()).toBe("originale");
  });
});

describe("httpErrorMessage", () => {
  it("prefers the backend `detail` field", () => {
    const err = new HttpError(400, "400 Bad Request", { detail: "too long" });
    expect(httpErrorMessage(err, "fallback")).toBe("too long");
  });

  it("falls back to the error message, then the provided default", () => {
    expect(httpErrorMessage(new HttpError(500, "500 err", {}), "fallback")).toBe(
      "500 err",
    );
    expect(httpErrorMessage("not an error", "fallback")).toBe("fallback");
  });
});

describe("httpList", () => {
  it("reads the total from the header", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse([1, 2], { headers: { "Content-Type": "application/json", "X-DeliR-Total": "40" } }),
    );
    await expect(httpList("/things")).resolves.toEqual({ rows: [1, 2], total: 40 });
  });

  it("says the total is unknown when the header is missing, not zero", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse([1, 2]));
    await expect(httpList("/things")).resolves.toEqual({ rows: [1, 2], total: null });
  });
});
