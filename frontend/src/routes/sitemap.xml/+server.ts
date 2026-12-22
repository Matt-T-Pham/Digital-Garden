import { createApiClient, type PostSummary } from '#lib/api/client.ts';
import { buildSitemapXml, CDN_CACHE_HEADERS, EDGE_CACHE_HEADERS } from '#lib/timeline.ts';
import type { RequestHandler } from './$types';

const MAX_SITEMAP_PAGES = 20;

export const GET: RequestHandler = async ({ fetch, platform, url }) => {
	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	try {
		const allPosts: PostSummary[] = [];
		let cursor: string | null = null;

		for (let page = 0; page < MAX_SITEMAP_PAGES; page += 1) {
			const res = await client.listPosts({ limit: 50, cursor });
			allPosts.push(...res.items);
			if (!res.has_more || !res.next_cursor) {
				break;
			}
			cursor = res.next_cursor;
		}

		const xml = buildSitemapXml({
			siteOrigin: url.origin,
			posts: allPosts
		});

		return new Response(xml, {
			status: 200,
			headers: {
				'content-type': 'application/xml; charset=utf-8',
				'cache-control': EDGE_CACHE_HEADERS.SYNDICATION,
				'cdn-cache-control': CDN_CACHE_HEADERS.SYNDICATION
			}
		});
	} catch {
		return new Response('Service temporarily unavailable', {
			status: 503,
			headers: {
				'content-type': 'text/plain; charset=utf-8',
				'cache-control': 'no-store',
				'retry-after': '30'
			}
		});
	}
};
