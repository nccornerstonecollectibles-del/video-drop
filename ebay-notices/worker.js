// Answers eBay's account-deletion notices. Runs as a Cloudflare Worker.
// CardHound never saves buyer names or usernames, so there is nothing to delete: this only confirms receipt and keeps nothing.
// Settings needed: VERIFICATION_TOKEN (32 to 80 letters, numbers, _ or -) and ENDPOINT (this worker's exact https address).
export default {
  async fetch(request, env) {
    if (request.method === 'POST') return new Response(null, { status: 204 });
    const code = new URL(request.url).searchParams.get('challenge_code');
    if (request.method !== 'GET' || !code) return new Response('ok');
    if (!env.VERIFICATION_TOKEN || !env.ENDPOINT) return new Response('Settings missing', { status: 500 });
    const bytes = new TextEncoder().encode(code + env.VERIFICATION_TOKEN + env.ENDPOINT);
    const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
    return Response.json({ challengeResponse: [...hash].map(b => b.toString(16).padStart(2, '0')).join('') });
  },
};
