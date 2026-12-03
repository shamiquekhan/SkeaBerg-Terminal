/**
 * Runtime proxy to the FastAPI backend.
 *
 * Deliberately NOT a next.config rewrite: rewrites are resolved at build time,
 * so the backend URL would be frozen into the build. This handler reads the
 * environment per request, which is what makes the same build work locally and
 * in deployment.
 */

const BACKEND = process.env.SKEABERG_API_URL ?? "http://127.0.0.1:8000";
const API_KEY = process.env.SKEABERG_API_KEY ?? "";

async function proxy(req: Request, path: string[]): Promise<Response> {
  const url = new URL(req.url);
  const target = `${BACKEND}/api/v1/${path.join("/")}${url.search}`;

  const headers: Record<string, string> = {
    "Content-Type": req.headers.get("content-type") ?? "application/json",
  };
  // Server-side only: the browser never sees SKEABERG_API_KEY.
  if (API_KEY) headers["X-API-Key"] = API_KEY;

  const init: RequestInit = {
    method: req.method,
    headers,
    cache: "no-store",
  };
  if (req.method !== "GET" && req.method !== "HEAD") {
    init.body = await req.text();
  }

  try {
    const upstream = await fetch(target, init);
    const body = await upstream.text();
    return new Response(body, {
      status: upstream.status,
      headers: { "Content-Type": upstream.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json(
      { ok: false, error: "backend_unreachable", message: `Could not reach ${BACKEND}` },
      { status: 502 },
    );
  }
}

type Ctx = { params: Promise<{ path: string[] }> };

export async function GET(req: Request, ctx: Ctx) {
  const { path } = await ctx.params;
  return proxy(req, path);
}

export async function POST(req: Request, ctx: Ctx) {
  const { path } = await ctx.params;
  return proxy(req, path);
}
