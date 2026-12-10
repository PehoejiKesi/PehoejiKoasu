const SYLLABLES_ORIGIN = 'https://raw.githubusercontent.com/PehoejiKesi/PehoejiKoasu/main/songs-syllables/';
const FILENAME_PATTERN = /^yt-[A-Za-z0-9_-]+\.json$/;

export async function onRequest({ request, params }) {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response('Method not allowed', {
      status: 405,
      headers: { Allow: 'GET, HEAD' },
    });
  }

  const filename = params.filename;
  if (typeof filename !== 'string' || !FILENAME_PATTERN.test(filename)) {
    return Response.json({ error: 'Not found' }, { status: 404 });
  }

  try {
    const upstream = await fetch(new URL(filename, SYLLABLES_ORIGIN), {
      headers: { Accept: 'application/json' },
    });

    if (upstream.status === 404) {
      return Response.json({ error: 'Not found' }, { status: 404 });
    }
    if (!upstream.ok) {
      return Response.json({ error: 'Timing data unavailable' }, { status: 502 });
    }

    const timingData = await upstream.json();
    if (timingData?.mode !== 'syllable' || timingData.songId !== filename.slice(0, -5)) {
      return Response.json({ error: 'Timing data unavailable' }, { status: 502 });
    }

    return new Response(request.method === 'HEAD' ? null : JSON.stringify(timingData), {
      status: 200,
      headers: {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'public, max-age=300, s-maxage=3600',
        'X-Content-Type-Options': 'nosniff',
      },
    });
  } catch (_) {
    return Response.json({ error: 'Timing data unavailable' }, { status: 502 });
  }
}
