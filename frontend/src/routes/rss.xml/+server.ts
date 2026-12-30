import { createApiClient } from '#lib/api/client.ts';
import { buildRssXml, CDN_CACHE_HEADERS, EDGE_CACHE_HEADERS } from '#lib/timeline.ts';
import type { RequestHandler } from './$types';

export const GET: RequestHandler = async ({ fetch, platform, url }) => {
	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	try {
		const feed = await client.listPosts({ limit: 50 });
		const xml = buildRssXml({
			siteOrigin: url.origin,
			posts: feed.items
		});

		return new Response(xml, {
			status: 200,
			headers: {
				'content-type': 'application/rss+xml; charset=utf-8',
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
