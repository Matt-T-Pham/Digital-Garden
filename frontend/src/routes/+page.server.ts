import { ApiError, createApiClient, type PostSummary, type Taxonomy } from '#lib/api/client.ts';
import {
	CDN_CACHE_HEADERS,
	EDGE_CACHE_HEADERS,
	NO_STORE_CACHE_HEADERS
} from '#lib/timeline.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ fetch, parent, platform, setHeaders, url }) => {
	const category = url.searchParams.get('category')?.trim() || null;
	const tag = url.searchParams.get('tag')?.trim() || null;
	const cursor = url.searchParams.get('cursor')?.trim() || null;
	const searchQuery = url.searchParams.get('q')?.trim() || '';

	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	let taxonomy: Taxonomy = { categories: [], tags: [] };
	let posts: PostSummary[] = [];
	let nextCursor: string | null = null;
	let hasMore = false;
	let apiError: string | null = null;

	try {
		const [parentData, feedOrSearch] = await Promise.all([
			parent(),
			searchQuery
				? client.searchPosts({
						q: searchQuery,
						category,
						tag,
						limit: 25
					})
				: client.listPosts({
						category,
						tag,
						cursor,
						limit: 20
					})
		]);

		taxonomy = parentData.taxonomy;
		posts = feedOrSearch.items;
		if ('has_more' in feedOrSearch) {
			hasMore = feedOrSearch.has_more;
			nextCursor = feedOrSearch.next_cursor ?? null;
		}
		setHeaders({
			'cache-control': searchQuery
				? 'public, max-age=30, s-maxage=60, stale-while-revalidate=600'
				: EDGE_CACHE_HEADERS.TIMELINE,
			'cdn-cache-control': searchQuery ? CDN_CACHE_HEADERS.SEARCH : CDN_CACHE_HEADERS.TIMELINE
		});
	} catch (err) {
		setHeaders(NO_STORE_CACHE_HEADERS);
		if (err instanceof ApiError) {
			apiError = err.detail;
		} else {
			apiError = 'Unable to reach the Digital Garden API origin.';
		}
	}

	return {
		taxonomy,
		posts,
		nextCursor,
		hasMore,
		activeCategory: category,
		activeTag: tag,
		searchQuery,
		apiError,
		canonicalUrl: `${url.origin}${url.pathname}`
	};
};
