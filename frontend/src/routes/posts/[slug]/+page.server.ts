import { error } from '@sveltejs/kit';
import { ApiError, createApiClient } from '#lib/api/client.ts';
import { buildOpenGraphImageUrl } from '#lib/components/media.ts';
import { parseMarkdownDocument } from '#lib/markdown/parser.ts';
import {
	CDN_CACHE_HEADERS,
	EDGE_CACHE_HEADERS,
	NO_STORE_CACHE_HEADERS
} from '#lib/timeline.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ fetch, params, platform, setHeaders, url }) => {
	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	try {
		const post = await client.getPost(params.slug);
		const parsed = await parseMarkdownDocument(post.content_markdown);

		setHeaders({
			'cache-control': EDGE_CACHE_HEADERS.POST_DETAIL,
			'cdn-cache-control': CDN_CACHE_HEADERS.POST_DETAIL
		});

		const coverMedia = post.media_items.find((item) => item.public_url === post.cover_image_url);
		const galleryMedia = post.media_items.filter(
			(item) => item.public_url !== post.cover_image_url
		);

		return {
			post,
			blocks: parsed.blocks,
			coverMedia: coverMedia ?? null,
			galleryMedia,
			ogImageUrl: buildOpenGraphImageUrl(post.cover_image_url),
			canonicalUrl: `${url.origin}${url.pathname}`
		};
	} catch (err) {
		setHeaders(NO_STORE_CACHE_HEADERS);
		if (err instanceof ApiError && err.status === 404) {
			error(404, 'Post not found');
		}
		error(503, 'Unable to load post from the Digital Garden origin.');
	}
};
