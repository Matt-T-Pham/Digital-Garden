import { ApiError, createApiClient, type PostSummary } from '#lib/api/client.ts';
import {
	CDN_CACHE_HEADERS,
	EDGE_CACHE_HEADERS,
	NO_STORE_CACHE_HEADERS
} from '#lib/timeline.ts';
import type { PageServerLoad } from './$types';

function currentUtcMonthDay(): string {
	const now = new Date();
	const month = String(now.getUTCMonth() + 1).padStart(2, '0');
	const day = String(now.getUTCDate()).padStart(2, '0');
	return `${month}-${day}`;
}

export const load: PageServerLoad = async ({ fetch, platform, setHeaders, url }) => {
	const requestedMonthDay = url.searchParams.get('month_day')?.trim() || null;

	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	let monthDay = requestedMonthDay ?? currentUtcMonthDay();
	let items: PostSummary[] = [];
	let errorMessage: string | null = null;

	try {
		const res = await client.listOnThisDay(
			requestedMonthDay ? { month_day: requestedMonthDay } : undefined
		);
		monthDay = res.month_day;
		items = res.items;
		setHeaders({
			'cache-control': EDGE_CACHE_HEADERS.ON_THIS_DAY,
			'cdn-cache-control': CDN_CACHE_HEADERS.ON_THIS_DAY
		});
	} catch (err) {
		setHeaders(NO_STORE_CACHE_HEADERS);
		if (err instanceof ApiError) {
			errorMessage = err.detail;
		} else {
			errorMessage = 'Unable to load On This Day entries from the origin.';
		}
	}

	return {
		monthDay,
		items,
		errorMessage,
		canonicalUrl: `${url.origin}${url.pathname}`
	};
};
