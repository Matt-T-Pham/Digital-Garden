import { json } from '@sveltejs/kit';
import { ApiError, createApiClient } from '#lib/api/client.ts';
import type { RequestHandler } from './$types';

export const GET: RequestHandler = async ({ fetch, platform, url }) => {
	const q = url.searchParams.get('q')?.trim() ?? '';
	if (!q) {
		return json({ query: '', items: [] }, { status: 200 });
	}

	const category = url.searchParams.get('category')?.trim() || null;
	const tag = url.searchParams.get('tag')?.trim() || null;
	const rawLimit = Number.parseInt(url.searchParams.get('limit') ?? '15', 10);
	const limit = Number.isFinite(rawLimit) ? Math.min(50, Math.max(1, rawLimit)) : 15;

	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	try {
		const result = await client.searchPosts({ q, category, tag, limit });
		return json(result, {
			status: 200,
			headers: {
				'cache-control': 'public, max-age=30, s-maxage=60, stale-while-revalidate=600'
			}
		});
	} catch (err) {
		if (err instanceof ApiError) {
			return json({ detail: err.detail }, { status: err.status });
		}
		return json({ detail: 'Unable to reach search origin.' }, { status: 503 });
	}
};
