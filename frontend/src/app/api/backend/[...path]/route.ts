import { NextRequest, NextResponse } from 'next/server';

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

const ALLOWED_GET_PATHS = new Set([
  'health',
  'api/v1/patients',
  'api/v1/trials/search',
  'api/v1/finops/summary',
  'api/v1/evals/latest',
]);

const ALLOWED_POST_PATHS = new Set(['api/v1/triage']);

const UPSTREAM_TIMEOUT_MS = 30_000;

function getBackendBaseUrl(): string {
  const raw =
    process.env.BACKEND_API_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    'http://127.0.0.1:8080';
  return raw.replace(/\/+$/, '');
}

function buildErrorResponse(detail: string, status: number): NextResponse {
  return NextResponse.json(
    { detail },
    { status, headers: { 'Cache-Control': 'no-store' } }
  );
}

async function proxyRequest(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> },
  method: 'GET' | 'POST'
): Promise<NextResponse> {
  const { path } = await context.params;
  const joinedPath = path.join('/');
  const allowlist = method === 'GET' ? ALLOWED_GET_PATHS : ALLOWED_POST_PATHS;

  if (!allowlist.has(joinedPath)) {
    return buildErrorResponse('Endpoint not exposed by BFF proxy.', 404);
  }

  const targetUrl = new URL(`${getBackendBaseUrl()}/${joinedPath}`);
  if (method === 'GET') {
    targetUrl.search = req.nextUrl.search;
  }

  try {
    const init: RequestInit = {
      method,
      cache: 'no-store',
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    };

    if (method === 'POST') {
      init.headers = { 'Content-Type': 'application/json' };
      init.body = await req.text();
    }

    const upstream = await fetch(targetUrl, init);
    const bodyText = await upstream.text();
    const contentType =
      upstream.headers.get('content-type') || 'application/json';

    return new NextResponse(bodyText, {
      status: upstream.status,
      headers: {
        'Content-Type': contentType,
        'Cache-Control': 'no-store',
      },
    });
  } catch {
    return buildErrorResponse(
      'Clinical Agent backend is unreachable or warming up from scale-to-zero. Retry in a few seconds or verify BACKEND_API_URL.',
      502
    );
  }
}

export async function GET(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  return proxyRequest(req, context, 'GET');
}

export async function POST(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  return proxyRequest(req, context, 'POST');
}
