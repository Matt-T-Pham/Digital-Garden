import { createApiClient } from '#lib/api/client.ts';
import { buildRssXml, EDGE_CACHE_HEADERS } from '#lib/timeline.ts';
import type { RequestHandler } from './$types';

export const GET: RequestHandler = async ({ fetch, platform, url }) => {
	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	const feed = await client.listPosts({ limit: 50 });
	const xml = buildRssXml({
		siteOrigin: url.origin,
		posts: feed.items
	});

	return new Response(xml, {
		status: 200,
		headers: {
			'content-type': 'application/rss+xml; charset=utf-8',
			'cache-control': EDGE_CACHE_HEADERS.SYNDICATION
		}
	});
};
