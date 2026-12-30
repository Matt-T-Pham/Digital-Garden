import { ApiError, createApiClient, type StudioPostSummary, type Taxonomy } from '#lib/api/client.ts';
import { extractCfAccessJwt } from '#lib/studio/proxy.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({
	fetch,
	parent,
	platform,
	request,
	cookies,
	setHeaders
}) => {
	setHeaders({
		'Cache-Control': 'private, no-store, max-age=0'
	});

	const cfJwt = extractCfAccessJwt(request, cookies);
	const authHeaders: Record<string, string> = {};
	if (cfJwt) {
		authHeaders['Cf-Access-Jwt-Assertion'] = cfJwt;
	}

	const api = createApiClient({
		fetch,
		platformEnv: platform?.env,
		headers: authHeaders
	});

	let posts: StudioPostSummary[] = [];
	let authorEmail: string | null = null;
	let taxonomy: Taxonomy = { categories: [], tags: [] };
	let accessDenied = false;
	let accessMessage: string | null = null;
	let apiError: string | null = null;

	try {
		const [studioResponse, parentData] = await Promise.all([
			api.studioListPosts({ status: 'all' }),
			parent()
		]);
		posts = studioResponse.items;
		authorEmail = studioResponse.author_email ?? null;
		taxonomy = parentData.taxonomy;
	} catch (err) {
		if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
			accessDenied = true;
			accessMessage = err.detail;
		} else {
			apiError = err instanceof Error ? err.message : 'Unable to reach Digital Garden Studio API.';
		}
	}

	return {
		posts,
		authorEmail,
		taxonomy,
		accessDenied,
		accessMessage,
		apiError
	};
};
