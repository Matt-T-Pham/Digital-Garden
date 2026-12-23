/**
 * Zero-Trust Cloudflare Access JWT extraction and strict Studio path allowlist helpers.
 * Kept in #lib/studio/proxy.ts so SvelteKit +server.ts endpoints export only HTTP verbs.
 */

const ALLOWED_STUDIO_PATH_RE = /^(?:posts(?:\/\d+)?|categories|tags|media(?:\/presign)?)$/;

export const STUDIO_CSRF_HEADER = 'X-Digital-Garden-Studio';
export const STUDIO_CSRF_VALUE = '1';
export const MAX_STUDIO_BODY_BYTES = 1024 * 1024;

export const PRIVATE_NO_STORE_HEADERS = {
	'Cache-Control': 'private, no-store, max-age=0',
	Vary: 'Origin, Sec-Fetch-Site, Cookie'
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

export type StudioMutationValidationResult =
	| { ok: true }
	| { ok: false; status: number; detail: string };

export function validateStudioMutationRequest(
	request: Request,
	expectedOrigin: string
): StudioMutationValidationResult {
	const secFetchSite = request.headers.get('sec-fetch-site')?.trim().toLowerCase();
	if (secFetchSite && secFetchSite !== 'same-origin' && secFetchSite !== 'none') {
		return {
			ok: false,
			status: 403,
			detail: 'Cross-site Studio mutations are forbidden.'
		};
	}

	const origin = request.headers.get('origin')?.trim();
	if (!origin || origin === 'null' || origin !== expectedOrigin) {
		return {
			ok: false,
			status: 403,
			detail: 'Invalid or missing Origin header for Studio mutation.'
		};
	}

	if (request.headers.get(STUDIO_CSRF_HEADER) !== STUDIO_CSRF_VALUE) {
		return {
			ok: false,
			status: 403,
			detail: 'Missing required Studio anti-CSRF header.'
		};
	}

	const method = request.method.toUpperCase();
	if (method === 'POST' || method === 'PATCH') {
		const contentType = request.headers.get('content-type')?.trim().toLowerCase() ?? '';
		if (!contentType.startsWith('application/json')) {
			return {
				ok: false,
				status: 415,
				detail: 'Studio mutations require Content-Type: application/json.'
			};
		}
		const contentLengthHeader = request.headers.get('content-length');
		if (contentLengthHeader !== null) {
			const parsedLength = Number.parseInt(contentLengthHeader, 10);
			if (Number.isFinite(parsedLength) && parsedLength > MAX_STUDIO_BODY_BYTES) {
				return {
					ok: false,
					status: 413,
					detail: 'Studio request payload exceeds the 1 MiB limit.'
				};
			}
		}
	}

	return { ok: true };
}

