import { API_BASE } from "./api";
import { authHeaders } from "./security";
import { requestRejected } from "./sessionEnd";

/** Thrown for any non-2xx response. `body` holds the parsed JSON error, if any. */
export class HttpError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.name = "HttpError";
    this.status = status;
    this.body = body;
  }
}

type HttpOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
};

function buildRequest(path: string, options: HttpOptions): Promise<Response> {
  const { body, headers, ...rest } = options;
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;

  return fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: authHeaders({
      ...(body !== undefined && !isForm
        ? { "Content-Type": "application/json" }
        : {}),
      ...headers,
    }),
    body:
      body === undefined
        ? undefined
        : isForm
          ? (body as FormData)
          : JSON.stringify(body),
  });
}

async function raise(response: Response): Promise<never> {
  if (response.status === 401) requestRejected();
  let parsed: unknown;
  try {
    parsed = await response.json();
  } catch {
    parsed = undefined;
  }
  throw new HttpError(
    response.status,
    `${response.status} ${response.statusText}`,
    parsed,
  );
}

/** Una risposta lunga parte con 200 prima di sapere come finisce: se e' un errore, il suo stato sta nel corpo. */
function settled<T>(parsed: unknown): T {
  const status = (parsed as { late_status?: unknown } | null | undefined)?.late_status;
  if (typeof status === "number") throw new HttpError(status, String(status), parsed);
  return parsed as T;
}

/**
 * Single entry point to the backend. Components never call `fetch` directly —
 * feature `api.ts` modules build query/mutation hooks on top of this.
 */
export async function http<T>(path: string, options: HttpOptions = {}): Promise<T> {
  const response = await buildRequest(path, options);

  if (!response.ok) {
    await raise(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return settled<T>(await response.json());
}

/**
 * Invio di un file grande con l'avanzamento (quota da 0 a 1): `fetch` non lo dice.
 * Stessi errori di `http`; senza risposta del server si comporta come `fetch`.
 */
export function httpUpload<T>(path: string, body: FormData, onProgress?: (share: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `${API_BASE}${path}`);
    new Headers(authHeaders()).forEach((value, name) => request.setRequestHeader(name, value));
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded / event.total);
    };
    request.onerror = () => reject(new TypeError("Failed to fetch"));
    request.onload = () => {
      const parsed = parsedBody(request.responseText);
      if (request.status >= 200 && request.status < 300) {
        try {
          resolve(settled<T>(parsed));
        } catch (error) {
          reject(error as Error);
        }
      } else {
        if (request.status === 401) requestRejected();
        reject(new HttpError(request.status, `${request.status} ${request.statusText}`, parsed));
      }
    };
    request.send(body);
  });
}

function parsedBody(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/** Authenticated binary download using the same error handling as JSON calls. */
export async function httpBlob(path: string, options: HttpOptions = {}): Promise<Blob> {
  const response = await buildRequest(path, options);
  if (!response.ok) {
    await raise(response);
  }
  return response.blob();
}

/** Una pagina di elenco: le righe arrivate, e quante ne esistono in tutto. */
export type ListPage<T> = {
  rows: T;
  /** Quante righe esistono davvero. `null` se il backend non lo ha detto. */
  total: number | null;
};

/**
 * Come `http`, ma tiene anche il conteggio che il backend scrive nelle
 * intestazioni.
 *
 * Le liste del workspace hanno un tetto (`X-DeliR-Total`, `X-DeliR-Returned`):
 * senza leggerlo, un elenco tagliato sarebbe indistinguibile da un elenco
 * completo, e chi lo guarda crederebbe di vedere tutto.
 */
export async function httpList<T>(
  path: string,
  options: HttpOptions = {},
): Promise<ListPage<T>> {
  const response = await buildRequest(path, options);

  if (!response.ok) {
    await raise(response);
  }

  // `Number(null)` e `Number("")` valgono 0: senza il controllo un'intestazione
  // assente diventerebbe "zero elementi in tutto" invece di "non si sa".
  const header = response.headers.get("X-DeliR-Total")?.trim();
  const total = header ? Number(header) : Number.NaN;
  return {
    rows: (await response.json()) as T,
    total: Number.isFinite(total) && total >= 0 ? total : null,
  };
}

/**
 * Streaming variant — auth and error handling stay centralised, but the caller
 * owns `response.body` (NDJSON / SSE reads). Throws `HttpError` on a non-2xx
 * response, same as `http`.
 */
export async function httpStream(
  path: string,
  options: HttpOptions = {},
): Promise<Response> {
  const response = await buildRequest(path, options);

  if (!response.ok) {
    await raise(response);
  }

  return response;
}

/** Human-readable message from a backend error (`{detail}` / `{error:{message}}`). */
export function httpErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof HttpError) {
    const body = error.body;
    if (body && typeof body === "object") {
      if ("detail" in body && typeof body.detail === "string") {
        return body.detail;
      }
      const nested = (body as { error?: { message?: unknown } }).error;
      if (nested && typeof nested.message === "string") {
        return nested.message;
      }
    }
    return error.message;
  }
  return error instanceof Error ? error.message : fallback;
}

/** Stable error code from the backend envelope (`{error:{code}}`), if any. */
export function httpErrorCode(error: unknown): string | null {
  if (!(error instanceof HttpError)) return null;
  const code = (error.body as { error?: { code?: unknown } } | null | undefined)?.error?.code;
  return typeof code === "string" ? code : null;
}
