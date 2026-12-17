import { createApiClient, type Taxonomy } from '#lib/api/client.ts';
import type { LayoutServerLoad } from './$types';

export const load: LayoutServerLoad = async ({ fetch, platform }) => {
	const client = createApiClient({
		fetch,
		platformEnv: platform?.env
	});

	let taxonomy: Taxonomy = { categories: [], tags: [] };
	try {
		taxonomy = await client.listTaxonomy();
	} catch {
		// Degrade gracefully when origin is temporarily unreachable.
	}

	return {
		taxonomy
	};
};
