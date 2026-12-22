import { json, type RequestHandler } from '@sveltejs/kit';
import { buildApiUrl, resolveApiBaseUrl } from '#lib/api/client.ts';
import {
	extractCfAccessJwt,
	MAX_STUDIO_BODY_BYTES,
	normalizeStudioSubpath,
	PRIVATE_NO_STORE_HEADERS,
	STUDIO_CSRF_HEADER,
	STUDIO_CSRF_VALUE,
	validateStudioMutationRequest
} from '#lib/studio/proxy.ts';

async function proxyStudioRequest(
	method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
	event: Parameters<RequestHandler>[0]
): Promise<Response> {
	const subpath = normalizeStudioSubpath(event.params.path ?? '');
	if (!subpath) {
		return json(
			{ detail: 'Unsupported Studio endpoint.' },
			{ status: 404, headers: PRIVATE_NO_STORE_HEADERS }
		);
	}

	if (method !== 'GET') {
		const check = validateStudioMutationRequest(event.request, event.url.origin);
		if (!check.ok) {
			return json(
				{ detail: check.detail },
				{ status: check.status, headers: PRIVATE_NO_STORE_HEADERS }
			);
		}
	}

	const baseUrl = resolveApiBaseUrl({ platformEnv: event.platform?.env });
	const query: Record<string, string> = {};
	if (method === 'GET') {
		for (const [key, value] of event.url.searchParams.entries()) {
			query[key] = value;
		}
	}
	const targetUrl = buildApiUrl(baseUrl, `/api/studio/${subpath}/`, query);

	const forwardHeaders = new Headers({
		Accept: 'application/json'
	});
	const cfJwt = extractCfAccessJwt(event.request, event.cookies);
	if (cfJwt) {
		forwardHeaders.set('Cf-Access-Jwt-Assertion', cfJwt);
	}
	if (method !== 'GET') {
		forwardHeaders.set(STUDIO_CSRF_HEADER, STUDIO_CSRF_VALUE);
	}

	let body: string | undefined;
	if (method === 'POST' || method === 'PATCH') {
		forwardHeaders.set('Content-Type', 'application/json');
		body = await event.request.text();
		if (new TextEncoder().encode(body).byteLength > MAX_STUDIO_BODY_BYTES) {
			return json(
				{ detail: 'Studio request payload exceeds the 1 MiB limit.' },
				{ status: 413, headers: PRIVATE_NO_STORE_HEADERS }
			);
		}
	}

	try {
		const upstream = await event.fetch(targetUrl, {
			method,
			headers: forwardHeaders,
			body
		});

		if (upstream.status === 204) {
			return new Response(null, {
				status: 204,
				headers: PRIVATE_NO_STORE_HEADERS
			});
		}

		const contentType = upstream.headers.get('content-type') ?? 'application/json';
		const rawBody = await upstream.text();
		return new Response(rawBody, {
			status: upstream.status,
			headers: {
				'Content-Type': contentType,
				...PRIVATE_NO_STORE_HEADERS
			}
		});
	} catch {
		return json(
			{ detail: 'Studio origin API is temporarily unreachable.' },
			{ status: 503, headers: PRIVATE_NO_STORE_HEADERS }
		);
	}
}

export const GET: RequestHandler = (event) => proxyStudioRequest('GET', event);
export const POST: RequestHandler = (event) => proxyStudioRequest('POST', event);
export const PATCH: RequestHandler = (event) => proxyStudioRequest('PATCH', event);
export const DELETE: RequestHandler = (event) => proxyStudioRequest('DELETE', event);
