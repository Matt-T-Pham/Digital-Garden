import { describe, expect, it, vi } from 'vitest';
import type { PostDetail, PostSummary } from './api/client.ts';
import {
	buildRssXml,
	buildSitemapXml,
	CDN_CACHE_HEADERS,
	EDGE_CACHE_HEADERS,
	formatLocalDate,
	formatMonthDayLabel,
	groupPostsByYearMonth
} from './timeline.ts';
import { handle as hooksHandle, SECURITY_HEADERS } from '../hooks.server.ts';
import { load as loadTimeline } from '../routes/+page.server.ts';
import { load as loadOnThisDay } from '../routes/on-this-day/+page.server.ts';
import { load as loadPostDetail } from '../routes/posts/[slug]/+page.server.ts';
import { GET as getRss } from '../routes/rss.xml/+server.ts';
import { GET as getSitemap } from '../routes/sitemap.xml/+server.ts';

function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'Content-Type': 'application/json' }
	});
}

function makePostSummary(overrides: Partial<PostSummary> = {}): PostSummary {
	return {
		id: 1,
		title: 'Kelp Forest Drift & Architecture',
		slug: 'kelp-forest-drift',
		excerpt: 'Notes on visibility & SQLite WAL.',
		cover_image_url: 'https://media.example.com/media/2026/12/kelp.webp',
		cover_blurhash: 'LEHV6nWB2yk8pyo0adR*.7kCMdnj',
		category: { id: 1, slug: 'scuba', name: 'Scuba', icon_key: 'waves' },
		tags: [{ id: 2, slug: 'monterey', name: 'Monterey' }],
		published_at: '2026-12-15T18:00:00Z',
		published_local_date: '2026-12-15',
		published_month_day: '12-15',
		updated_at: '2026-12-15T19:00:00Z',
		...overrides
	};
}

describe('timeline grouping, date formatting, and XML syndication', () => {
	it('groups posts chronologically by Year and Month without timezone shift', () => {
		const posts = [
			makePostSummary({ id: 1, published_local_date: '2026-12-15', published_month_day: '12-15' }),
			makePostSummary({ id: 2, published_local_date: '2026-12-01', published_month_day: '12-01' }),
			makePostSummary({ id: 3, published_local_date: '2026-03-10', published_month_day: '03-10' }),
			makePostSummary({ id: 4, published_local_date: '2024-02-29', published_month_day: '02-29' })
		];

		const grouped = groupPostsByYearMonth(posts);
		expect(grouped.map((y) => y.year)).toEqual([2026, 2024]);
		expect(grouped[0].months.map((m) => m.monthLabel)).toEqual(['December', 'March']);
		expect(grouped[0].months[0].posts).toHaveLength(2);
		expect(grouped[1].months[0].monthLabel).toBe('February');

		expect(formatLocalDate('2024-02-29')).toBe('Feb 29, 2024');
		expect(formatMonthDayLabel('02-29')).toBe('February 29');
	});

	it('generates XML-escaped RSS 2.0 and Sitemap documents', () => {
		const post = makePostSummary({
			title: 'BJJ & <SQLite> "WAL" Notes',
			excerpt: "R&D notes from Matt's garden."
		});

		const rss = buildRssXml({ siteOrigin: 'https://garden.example.com/', posts: [post] });
		expect(rss).toContain('<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">');
		expect(rss).toContain(
			'<atom:link href="https://garden.example.com/rss.xml" rel="self" type="application/rss+xml" />'
		);
		expect(rss).toContain('<title>BJJ &amp; &lt;SQLite&gt; &quot;WAL&quot; Notes</title>');
		expect(rss).toContain('<description>R&amp;D notes from Matt&apos;s garden.</description>');
		expect(rss).toContain('<guid isPermaLink="true">https://garden.example.com/posts/kelp-forest-drift</guid>');

		const sitemap = buildSitemapXml({ siteOrigin: 'https://garden.example.com', posts: [post] });
		expect(sitemap).toContain('<loc>https://garden.example.com/</loc>');
		expect(sitemap).toContain('<loc>https://garden.example.com/on-this-day</loc>');
		expect(sitemap).toContain('<loc>https://garden.example.com/posts/kelp-forest-drift</loc>');
		expect(sitemap).toContain('<lastmod>2026-12-15</lastmod>');
	});
});

describe('SvelteKit edge-cached route handlers & loaders', () => {
	it('serves /rss.xml and paginated /sitemap.xml with s-maxage and CDN stale-if-error headers', async () => {
		const p1 = makePostSummary({ id: 1, slug: 'post-one' });
		const p2 = makePostSummary({ id: 2, slug: 'post-two' });

		const rssFetch = vi
			.fn<typeof fetch>()
			.mockResolvedValue(jsonResponse({ items: [p1], next_cursor: null, has_more: false }));
		const rssRes = await getRss({
			fetch: rssFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/rss.xml')
		} as never);

		expect(rssRes.status).toBe(200);
		expect(rssRes.headers.get('content-type')).toBe('application/rss+xml; charset=utf-8');
		expect(rssRes.headers.get('cache-control')).toBe(EDGE_CACHE_HEADERS.SYNDICATION);
		expect(rssRes.headers.get('cdn-cache-control')).toBe(CDN_CACHE_HEADERS.SYNDICATION);
		expect(await rssRes.text()).toContain('https://garden.example.com/posts/post-one');

		const sitemapFetch = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(jsonResponse({ items: [p1], next_cursor: 'cur-1', has_more: true }))
			.mockResolvedValueOnce(jsonResponse({ items: [p2], next_cursor: null, has_more: false }));
		const sitemapRes = await getSitemap({
			fetch: sitemapFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/sitemap.xml')
		} as never);

		expect(sitemapRes.status).toBe(200);
		expect(sitemapRes.headers.get('cache-control')).toBe(EDGE_CACHE_HEADERS.SYNDICATION);
		expect(sitemapRes.headers.get('cdn-cache-control')).toBe(CDN_CACHE_HEADERS.SYNDICATION);
		const sitemapText = await sitemapRes.text();
		expect(sitemapText).toContain('/posts/post-one');
		expect(sitemapText).toContain('/posts/post-two');
	});

	it('loads timeline feed, post detail with runtime Markdown + OpenGraph 1200x630, and on-this-day with clean canonical URLs', async () => {
		const summary = makePostSummary();
		const headersCalls: Record<string, string>[] = [];
		const setHeaders = (h: Record<string, string>) => headersCalls.push(h);

		// 1. Timeline loader reuses parent() taxonomy (1 upstream fetch only)
		const timelineFetch = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				jsonResponse({ items: [summary], next_cursor: 'next-1', has_more: true })
			);

		const timelineData = (await loadTimeline({
			fetch: timelineFetch,
			parent: async () => ({ taxonomy: { categories: [summary.category], tags: summary.tags } }),
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			setHeaders,
			url: new URL('https://garden.example.com/?category=scuba&utm_source=test')
		} as never))!;

		expect(timelineFetch).toHaveBeenCalledTimes(1);
		expect(headersCalls[0]['cache-control']).toBe(EDGE_CACHE_HEADERS.TIMELINE);
		expect(headersCalls[0]['cdn-cache-control']).toBe(CDN_CACHE_HEADERS.TIMELINE);
		expect(timelineData.canonicalUrl).toBe('https://garden.example.com/');
		expect(timelineData.posts).toHaveLength(1);
		expect(timelineData.nextCursor).toBe('next-1');
		expect(timelineData.activeCategory).toBe('scuba');

		// 2. Post detail loader (runtime unified/DOMPurify + GearLoadout + 1200x630 OG image)
		const detail: PostDetail = {
			...summary,
			content_markdown:
				'# Dive Notes\n\n:::gear-loadout{title="Rig"}\n- Fins | 1.2 kg\n:::\n',
			media_items: []
		};
		const detailFetch = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(detail));
		const detailData = (await loadPostDetail({
			fetch: detailFetch,
			params: { slug: 'kelp-forest-drift' },
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			setHeaders,
			url: new URL('https://garden.example.com/posts/kelp-forest-drift?ref=rss')
		} as never))!;

		expect(headersCalls[1]['cache-control']).toBe(EDGE_CACHE_HEADERS.POST_DETAIL);
		expect(headersCalls[1]['cdn-cache-control']).toBe(CDN_CACHE_HEADERS.POST_DETAIL);
		expect(detailData.canonicalUrl).toBe('https://garden.example.com/posts/kelp-forest-drift');
		expect(detailData.blocks.map((b: { type: string }) => b.type)).toEqual([
			'html',
			'gear-loadout'
		]);
		expect(detailData.ogImageUrl).toBe(
			'https://media.example.com/cdn-cgi/image/width=1200,height=630,fit=cover,format=jpeg,quality=85/media/2026/12/kelp.webp'
		);

		// 3. On This Day loader
		const otdFetch = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(jsonResponse({ month_day: '02-29', items: [summary] }));
		const otdData = (await loadOnThisDay({
			fetch: otdFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			setHeaders,
			url: new URL('https://garden.example.com/on-this-day?month_day=02-29')
		} as never))!;

		expect(headersCalls[2]['cache-control']).toBe(EDGE_CACHE_HEADERS.ON_THIS_DAY);
		expect(headersCalls[2]['cdn-cache-control']).toBe(CDN_CACHE_HEADERS.ON_THIS_DAY);
		expect(otdData.canonicalUrl).toBe('https://garden.example.com/on-this-day');
		expect(otdData.monthDay).toBe('02-29');
		expect(otdData.items).toHaveLength(1);
	});

	it('emits Cache-Control: no-store on origin outages and returns 503 Retry-After for XML feeds', async () => {
		const failingFetch = vi.fn<typeof fetch>().mockRejectedValue(new Error('origin down'));
		const tlHeaders = vi.fn();
		const tlResult = (await loadTimeline({
			fetch: failingFetch,
			parent: async () => ({ taxonomy: { categories: [], tags: [] } }),
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			setHeaders: tlHeaders,
			url: new URL('https://garden.example.com/')
		} as never))!;
		expect(tlResult.apiError).toBeTruthy();
		expect(tlHeaders).toHaveBeenCalledWith({ 'cache-control': 'no-store' });

		const otdHeaders = vi.fn();
		const otdResult = (await loadOnThisDay({
			fetch: failingFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			setHeaders: otdHeaders,
			url: new URL('https://garden.example.com/on-this-day')
		} as never))!;
		expect(otdResult.errorMessage).toBeTruthy();
		expect(otdHeaders).toHaveBeenCalledWith({ 'cache-control': 'no-store' });

		const rssErr = await getRss({
			fetch: failingFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/rss.xml')
		} as never);
		expect(rssErr.status).toBe(503);
		expect(rssErr.headers.get('cache-control')).toBe('no-store');
		expect(rssErr.headers.get('retry-after')).toBe('30');

		const sitemapErr = await getSitemap({
			fetch: failingFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/sitemap.xml')
		} as never);
		expect(sitemapErr.status).toBe(503);
		expect(sitemapErr.headers.get('cache-control')).toBe('no-store');
		expect(sitemapErr.headers.get('retry-after')).toBe('30');
	});

	it('attaches defensive security headers via SvelteKit server hook', async () => {
		const response = await hooksHandle({
			event: {} as never,
			resolve: async () => new Response('ok', { status: 200 })
		});
		for (const [name, expected] of Object.entries(SECURITY_HEADERS)) {
			expect(response.headers.get(name)).toBe(expected);
		}
	});
});
