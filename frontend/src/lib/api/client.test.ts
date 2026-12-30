import { describe, expect, it, vi } from 'vitest';
import {
	ApiError,
	buildApiUrl,
	createApiClient,
	resolveApiBaseUrl,
	type PostDetail,
	type PostFeedPage
} from './client.ts';

function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'Content-Type': 'application/json' }
	});
}

describe('resolveApiBaseUrl and buildApiUrl', () => {
	it('prioritizes explicit baseUrl over platformEnv and strips trailing slashes', () => {
		expect(
			resolveApiBaseUrl({
				baseUrl: 'https://garden.example.com/api///',
				platformEnv: { INTERNAL_API_URL: 'http://backend:8000/api' }
			})
		).toBe('https://garden.example.com/api');

		expect(
			resolveApiBaseUrl({
				platformEnv: {
					INTERNAL_API_URL: 'http://backend:8000/api/',
					PUBLIC_API_URL: 'https://public.example.com/api'
				}
			})
		).toBe('http://backend:8000/api');
	});

	it('avoids doubling /api when baseUrl already ends with /api', () => {
		expect(buildApiUrl('http://backend:8000/api', '/api/posts/', { category: 'scuba' })).toBe(
			'http://backend:8000/api/posts/?category=scuba'
		);
		expect(buildApiUrl('https://origin.example.com', '/api/posts/', { limit: 10 })).toBe(
			'https://origin.example.com/api/posts/?limit=10'
		);
	});
});

describe('createApiClient', () => {
	it('fetches paginated posts with omitted null/undefined query parameters', async () => {
		const feedPayload: PostFeedPage = {
			items: [],
			next_cursor: 'eyJwIjoiMjAyNi0xMi0xNSIsImkiOjF9',
			has_more: true
		};
		const mockFetch = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(feedPayload));
		const client = createApiClient({
			baseUrl: 'http://backend:8000/api',
			fetch: mockFetch
		});

		const result = await client.listPosts({
			category: 'engineering',
			tag: null,
			cursor: undefined,
			limit: 12
		});

		expect(result).toEqual(feedPayload);
		expect(mockFetch).toHaveBeenCalledTimes(1);
		const [calledUrl, calledInit] = mockFetch.mock.calls[0];
		expect(calledUrl).toBe('http://backend:8000/api/posts/?category=engineering&limit=12');
		expect(calledInit?.method).toBe('GET');
		expect(new Headers(calledInit?.headers).get('accept')).toBe('application/json');
	});

	it('URL-encodes slugs on getPost and fetches post detail', async () => {
		const postPayload: PostDetail = {
			id: 7,
			title: 'Monterey Kelp Drift',
			slug: 'monterey-kelp-drift',
			excerpt: 'Visibility at 18m.',
			cover_image_url: null,
			cover_blurhash: null,
			category: { id: 1, slug: 'scuba', name: 'Scuba', icon_key: 'waves' },
			tags: [{ id: 2, slug: 'monterey', name: 'Monterey' }],
			published_at: '2026-12-15T18:00:00Z',
			published_local_date: '2026-12-15',
			published_month_day: '12-15',
			updated_at: '2026-12-15T18:00:00Z',
			content_markdown: '# Dive Log',
			media_items: []
		};
		const mockFetch = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(postPayload));
		const client = createApiClient({
			baseUrl: 'http://backend:8000/api',
			fetch: mockFetch
		});

		const detail = await client.getPost('monterey-kelp-drift');
		expect(detail.slug).toBe('monterey-kelp-drift');
		expect(mockFetch.mock.calls[0][0]).toBe(
			'http://backend:8000/api/posts/monterey-kelp-drift/'
		);
	});

	it('supports health, taxonomy, on-this-day, and FTS5 search endpoints', async () => {
		const mockFetch = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(jsonResponse({ status: 'ok' }))
			.mockResolvedValueOnce(jsonResponse({ categories: [], tags: [] }))
			.mockResolvedValueOnce(jsonResponse({ month_day: '02-29', items: [] }))
			.mockResolvedValueOnce(jsonResponse({ query: 'car-camping-rav4', items: [] }));

		const client = createApiClient({
			baseUrl: 'http://backend:8000/api',
			fetch: mockFetch
		});

		expect(await client.getHealth()).toEqual({ status: 'ok' });
		expect(await client.listTaxonomy()).toEqual({ categories: [], tags: [] });
		expect(await client.listOnThisDay({ month_day: '02-29' })).toEqual({
			month_day: '02-29',
			items: []
		});
		expect(
			await client.searchPosts({
				q: 'car-camping-rav4',
				category: 'expeditions',
				limit: 5
			})
		).toEqual({ query: 'car-camping-rav4', items: [] });

		expect(mockFetch.mock.calls[0][0]).toBe('http://backend:8000/api/health');
		expect(mockFetch.mock.calls[1][0]).toBe('http://backend:8000/api/taxonomy/');
		expect(mockFetch.mock.calls[2][0]).toBe('http://backend:8000/api/on-this-day/?month_day=02-29');
		expect(mockFetch.mock.calls[3][0]).toBe(
			'http://backend:8000/api/search/?q=car-camping-rav4&category=expeditions&limit=5'
		);
	});

	it('throws typed ApiError with JSON detail or fallback status text on non-2xx responses', async () => {
		const mockFetch = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(jsonResponse({ detail: 'Not Found' }, 404))
			.mockResolvedValueOnce(
				new Response('<html>Bad Gateway</html>', {
					status: 502,
					statusText: 'Bad Gateway',
					headers: { 'Content-Type': 'text/html' }
				})
			);

		const client = createApiClient({
			baseUrl: 'http://backend:8000/api',
			fetch: mockFetch
		});

		await expect(client.getPost('missing-slug')).rejects.toMatchObject({
			name: 'ApiError',
			status: 404,
			detail: 'Not Found',
			url: 'http://backend:8000/api/posts/missing-slug/'
		});

		await expect(client.listPosts()).rejects.toSatisfy((err: unknown) => {
			return err instanceof ApiError && err.status === 502 && err.detail === 'Bad Gateway';
		});
	});
});
