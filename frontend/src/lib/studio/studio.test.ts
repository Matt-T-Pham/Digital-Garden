import { render } from 'svelte/server';
import { describe, expect, it, vi } from 'vitest';
import {
	GET as studioProxyGet,
	POST as studioProxyPost
} from '../../routes/api/studio/[...path]/+server.ts';
import { load as studioPageLoad } from '../../routes/studio/+page.server.ts';
import StudioPage from '../../routes/studio/+page.svelte';
import { extractCfAccessJwt, normalizeStudioSubpath } from './proxy.ts';
import {
	GEAR_LOADOUT_TEMPLATE,
	getLocalIsoDate,
	insertSnippetAtCursor,
	TRAVEL_LOG_TEMPLATE
} from './templates.ts';

describe('Studio Zero-Trust proxy and path allowlist', () => {
	it('accepts only allowlisted Studio subpaths and blocks traversal or arbitrary API paths', () => {
		expect(normalizeStudioSubpath('posts')).toBe('posts');
		expect(normalizeStudioSubpath('/posts/42/')).toBe('posts/42');
		expect(normalizeStudioSubpath('categories')).toBe('categories');
		expect(normalizeStudioSubpath('tags')).toBe('tags');
		expect(normalizeStudioSubpath('media/presign')).toBe('media/presign');
		expect(normalizeStudioSubpath('media')).toBe('media');

		expect(normalizeStudioSubpath('../admin/login')).toBeNull();
		expect(normalizeStudioSubpath('posts/abc')).toBeNull();
		expect(normalizeStudioSubpath('health')).toBeNull();
	});

	it('forwards Cf-Access-Jwt-Assertion header (or CF_Authorization cookie) with private no-store cache headers', async () => {
		const mockFetch = vi.fn<typeof fetch>().mockResolvedValue(
			new Response(JSON.stringify({ items: [], author_email: 'matt@example.com' }), {
				status: 200,
				headers: { 'Content-Type': 'application/json' }
			})
		);

		const res = await studioProxyGet({
			fetch: mockFetch,
			params: { path: 'posts' },
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/api/studio/posts?status=draft'),
			request: new Request('https://garden.example.com/api/studio/posts?status=draft'),
			cookies: { get: (name: string) => (name === 'CF_Authorization' ? 'cookie-jwt-123' : undefined) }
		} as never);

		expect(res.status).toBe(200);
		expect(res.headers.get('cache-control')).toBe('private, no-store, max-age=0');
		expect(mockFetch.mock.calls[0][0]).toBe('http://backend:8000/api/studio/posts/?status=draft');
		const forwardedHeaders = new Headers(mockFetch.mock.calls[0][1]?.headers);
		expect(forwardedHeaders.get('cf-access-jwt-assertion')).toBe('cookie-jwt-123');

		// Explicit header takes precedence over cookie
		const jwtFromHeader = extractCfAccessJwt(
			new Request('https://garden.example.com/studio', {
				headers: { 'Cf-Access-Jwt-Assertion': 'header-jwt-999' }
			}),
			{ get: () => 'cookie-jwt-123' }
		);
		expect(jwtFromHeader).toBe('header-jwt-999');

		// Disallowed subpath returns 404 without hitting upstream fetch
		const blocked = await studioProxyPost({
			fetch: mockFetch,
			params: { path: '../../admin' },
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/api/studio/../../admin'),
			request: new Request('https://garden.example.com/api/studio/../../admin', { method: 'POST' }),
			cookies: { get: () => undefined }
		} as never);
		expect(blocked.status).toBe(404);
		expect(blocked.headers.get('cache-control')).toBe('private, no-store, max-age=0');
		expect(mockFetch).toHaveBeenCalledTimes(1);
	});
});

describe('Studio server loader, templates, and SSR locked/open states', () => {
	it('returns accessDenied=true when backend rejects unauthenticated /studio with 403', async () => {
		const mockFetch = vi.fn<typeof fetch>().mockImplementation(
			async () =>
				new Response(JSON.stringify({ detail: 'Cloudflare Access authentication required.' }), {
					status: 403,
					headers: { 'Content-Type': 'application/json' }
				})
		);
		const setHeaders = vi.fn();

		const result = (await studioPageLoad({
			fetch: mockFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			request: new Request('https://garden.example.com/studio'),
			cookies: { get: () => undefined },
			setHeaders
		} as never)) as { accessDenied: boolean; accessMessage: string | null; posts: unknown[] };

		expect(setHeaders).toHaveBeenCalledWith({
			'Cache-Control': 'private, no-store, max-age=0'
		});
		expect(result.accessDenied).toBe(true);
		expect(result.accessMessage).toContain('Cloudflare Access');
		expect(result.posts).toEqual([]);

		// SSR renders locked screen with noindex robots tag and zero leaked editor markup
		const lockedHtml = render(StudioPage, {
			props: {
				data: {
					...result,
					authorEmail: null,
					taxonomy: { categories: [], tags: [] },
					apiError: null
				} as never
			}
		});
		expect(lockedHtml.head).toContain('noindex, nofollow');
		expect(lockedHtml.body).toContain('Studio Access Locked');
		expect(lockedHtml.body).not.toContain('Publish Live');
	});

	it('inserts Markdown travel/gear templates cleanly and formats local YYYY-MM-DD dates', () => {
		const formatted = getLocalIsoDate(new Date(2027, 0, 28));
		expect(formatted).toBe('2027-01-28');

		const inserted = insertSnippetAtCursor('Intro paragraph.', GEAR_LOADOUT_TEMPLATE, 16, 16);
		expect(inserted.value).toContain('Intro paragraph.\n\n:::gear-loadout');
		expect(TRAVEL_LOG_TEMPLATE).toContain(':::gear-loadout');
	});
});
