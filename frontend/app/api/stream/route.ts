export const dynamic = 'force-dynamic';

export async function GET(request: Request) {
  try {
    const base = process.env.API_INTERNAL_URL || 'http://127.0.0.1:8120';
    const upstream = await fetch(`${base}/api/stream`, {
      headers: { Accept: 'text/event-stream' },
      cache: 'no-store',
      signal: request.signal,
    });
    if (!upstream.ok || !upstream.body) return new Response('Event source unavailable', { status: 503 });
    return new Response(upstream.body, { headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      Connection: 'keep-alive',
      'X-Accel-Buffering': 'no',
    } });
  } catch {
    return new Response('Event source unavailable', { status: 503 });
  }
}
