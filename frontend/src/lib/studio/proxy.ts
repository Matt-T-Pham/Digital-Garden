/**
 * Zero-Trust Cloudflare Access JWT extraction and strict Studio path allowlist helpers.
 * Kept in #lib/studio/proxy.ts so SvelteKit +server.ts endpoints export only HTTP verbs.
 */

const ALLOWED_STUDIO_PATH_RE = /^(?:posts(?:\/\d+)?|categories|tags|media(?:\/presign)?)$/;

export const PRIVATE_NO_STORE_HEADERS = {
	'Cache-Control': 'private, no-store, max-age=0'
} as const;

export function extractCfAccessJwt(
	request: Request,
	cookies: { get: (name: string) => string | undefined }
): string | null {
	const headerJwt = request.headers.get('cf-access-jwt-assertion')?.trim();
	if (headerJwt) {
		return headerJwt;
	}
	const cookieJwt = cookies.get('CF_Authorization')?.trim();
	return cookieJwt || null;
}

export function normalizeStudioSubpath(rawPath: string): string | null {
	const cleaned = rawPath.trim().replace(/^\/+|\/+$/g, '');
	if (!ALLOWED_STUDIO_PATH_RE.test(cleaned)) {
		return null;
	}
	return cleaned;
}
