import { render } from 'svelte/server';
import { describe, expect, it, vi } from 'vitest';
import {
	DELETE as studioProxyDelete,
	GET as studioProxyGet,
	POST as studioProxyPost
} from '../../routes/api/studio/[...path]/+server.ts';
import { load as studioPageLoad } from '../../routes/studio/+page.server.ts';
import StudioPage from '../../routes/studio/+page.svelte';
import { extractSafeExifMetadata } from './exifUpload.ts';
import {
	extractCfAccessJwt,
	MAX_STUDIO_BODY_BYTES,
	normalizeStudioSubpath,
	STUDIO_CSRF_HEADER,
	STUDIO_CSRF_VALUE
} from './proxy.ts';
import {
	GEAR_LOADOUT_TEMPLATE,
	getLocalIsoDate,
	insertSnippetAtCursor,
	TRAVEL_LOG_TEMPLATE
} from './templates.ts';

function buildMinimalExifJpeg(): ArrayBuffer {
	// Little-endian TIFF with IFD0 (Make=Fujifilm, ExifIFD ptr, GPS IFD 0x8825 ptr) + ExifIFD (ISO=200)
	const makeBytes = new TextEncoder().encode('Fujifilm\0');
	const tiff = new Uint8Array(128);
	const view = new DataView(tiff.buffer);
	view.setUint16(0, 0x4949, false); // little-endian
	view.setUint16(2, 42, true);
	view.setUint32(4, 8, true); // IFD0 offset

	// IFD0: 3 entries (Make, ExifIFD, GPSInfoIFD)
	const ifd0 = 8;
	view.setUint16(ifd0, 3, true);
	const exifIfdOffset = 60;
	const makeOffset = 90;

	// Entry 0: Make (0x010f, ASCII=2)
	view.setUint16(ifd0 + 2, 0x010f, true);
	view.setUint16(ifd0 + 4, 2, true);
	view.setUint32(ifd0 + 6, makeBytes.length, true);
	view.setUint32(ifd0 + 10, makeOffset, true);

	// Entry 1: ExifIFD (0x8769, LONG=4)
	view.setUint16(ifd0 + 14, 0x8769, true);
	view.setUint16(ifd0 + 16, 4, true);
	view.setUint32(ifd0 + 18, 1, true);
	view.setUint32(ifd0 + 22, exifIfdOffset, true);

	// Entry 2: GPSInfoIFD (0x8825, LONG=4) — must be ignored by extractSafeExifMetadata
	view.setUint16(ifd0 + 26, 0x8825, true);
	view.setUint16(ifd0 + 28, 4, true);
	view.setUint32(ifd0 + 30, 1, true);
	view.setUint32(ifd0 + 34, 112, true);

	// Next IFD offset = 0
	view.setUint32(ifd0 + 38, 0, true);

	// ExifIFD: 1 entry (ISO=200, tag 0x8827, SHORT=3)
	view.setUint16(exifIfdOffset, 1, true);
	view.setUint16(exifIfdOffset + 2, 0x8827, true);
	view.setUint16(exifIfdOffset + 4, 3, true);
	view.setUint32(exifIfdOffset + 6, 1, true);
	view.setUint16(exifIfdOffset + 10, 200, true);
	view.setUint32(exifIfdOffset + 14, 0, true);

	// Make string bytes
	tiff.set(makeBytes, makeOffset);

	// Wrap in JPEG SOI + APP1 ("Exif\0\0" + TIFF) + EOI
	const app1Len = 2 + 6 + tiff.length;
	const jpeg = new Uint8Array(2 + 2 + app1Len + 2);
	const jv = new DataView(jpeg.buffer);
	jv.setUint16(0, 0xffd8, false);
	jv.setUint16(2, 0xffe1, false);
	jv.setUint16(4, app1Len, false);
	jpeg.set([0x45, 0x78, 0x69, 0x66, 0x00, 0x00], 6);
	jpeg.set(tiff, 12);
	jv.setUint16(12 + tiff.length, 0xffd9, false);
	return jpeg.buffer;
}

describe('Studio Zero-Trust proxy, CSRF checks, and path allowlist', () => {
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

	it('forwards Cf-Access-Jwt-Assertion header (or CF_Authorization cookie) with private no-store + Vary headers', async () => {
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
		expect(res.headers.get('vary')).toBe('Origin, Sec-Fetch-Site, Cookie');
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

	it('blocks cross-origin, Origin: null, wrong Content-Type, oversized, and missing-CSRF-header mutations', async () => {
		const mockFetch = vi.fn<typeof fetch>().mockImplementation(
			async () =>
				new Response(JSON.stringify({ id: 1 }), {
					status: 201,
					headers: { 'Content-Type': 'application/json' }
				})
		);
		const url = new URL('https://garden.example.com/api/studio/posts');

		const makePostEvent = (headers: Record<string, string>, body = '{"title":"Hi"}') =>
			({
				fetch: mockFetch,
				params: { path: 'posts' },
				platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
				url,
				request: new Request(url, { method: 'POST', headers, body }),
				cookies: { get: (name: string) => (name === 'CF_Authorization' ? 'cookie-jwt-123' : undefined) }
			}) as never;

		const baseHeaders = {
			Origin: 'https://garden.example.com',
			'Content-Type': 'application/json',
			[STUDIO_CSRF_HEADER]: STUDIO_CSRF_VALUE
		};

		// Cross-origin Origin
		expect(
			(await studioProxyPost(makePostEvent({ ...baseHeaders, Origin: 'https://evil.example' })))
				.status
		).toBe(403);
		// Sandboxed iframe Origin: null
		expect(
			(await studioProxyPost(makePostEvent({ ...baseHeaders, Origin: 'null' }))).status
		).toBe(403);
		// Cross-site Fetch Metadata
		expect(
			(
				await studioProxyPost(
					makePostEvent({ ...baseHeaders, 'Sec-Fetch-Site': 'cross-site' })
				)
			).status
		).toBe(403);
		// Missing custom anti-CSRF header
		expect(
			(
				await studioProxyPost(
					makePostEvent({ Origin: baseHeaders.Origin, 'Content-Type': 'application/json' })
				)
			).status
		).toBe(403);
		// Non-JSON form Content-Type
		expect(
			(
				await studioProxyPost(
					makePostEvent({ ...baseHeaders, 'Content-Type': 'text/plain' }, 'hello')
				)
			).status
		).toBe(415);
		// Oversized > 1 MiB body
		const oversizedBody = JSON.stringify({ content: 'a'.repeat(MAX_STUDIO_BODY_BYTES + 16) });
		expect((await studioProxyPost(makePostEvent(baseHeaders, oversizedBody))).status).toBe(413);

		// None of the rejected requests reached the upstream backend
		expect(mockFetch).toHaveBeenCalledTimes(0);

		// Valid same-origin JSON mutation with CSRF header succeeds and forwards header
		const okRes = await studioProxyPost(makePostEvent(baseHeaders));
		expect(okRes.status).toBe(201);
		const upstreamHeaders = new Headers(mockFetch.mock.calls[0][1]?.headers);
		expect(upstreamHeaders.get(STUDIO_CSRF_HEADER)).toBe(STUDIO_CSRF_VALUE);

		// Valid DELETE requires same-origin + CSRF header
		const badDelete = await studioProxyDelete({
			fetch: mockFetch,
			params: { path: 'posts/1' },
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/api/studio/posts/1'),
			request: new Request('https://garden.example.com/api/studio/posts/1', {
				method: 'DELETE',
				headers: { Origin: 'https://garden.example.com' }
			}),
			cookies: { get: () => 'cookie-jwt-123' }
		} as never);
		expect(badDelete.status).toBe(403);
	});
});

describe('Studio EXIF extraction, server loader, templates, and SSR locked/open states', () => {
	it('extracts allowlisted JPEG exposure metadata while ignoring GPS IFD (0x8825)', () => {
		const meta = extractSafeExifMetadata(buildMinimalExifJpeg());
		expect(meta).toEqual({ make: 'Fujifilm', iso: 200 });
		expect(extractSafeExifMetadata(new ArrayBuffer(4))).toBeNull();
	});

	it('returns accessDenied=true when backend rejects unauthenticated /studio with 403 and reuses parent taxonomy', async () => {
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
			parent: async () => ({ taxonomy: { categories: [], tags: [] } }),
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			request: new Request('https://garden.example.com/studio'),
			cookies: { get: () => undefined },
			setHeaders
		} as never)) as { accessDenied: boolean; accessMessage: string | null; posts: unknown[] };

		expect(setHeaders).toHaveBeenCalledWith({
			'Cache-Control': 'private, no-store, max-age=0'
		});
		expect(mockFetch).toHaveBeenCalledTimes(1);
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
