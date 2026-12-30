/**
 * Typed fetch wrapper backed strictly by OpenAPI 3.1 types auto-generated in ./schema.d.ts.
 * Never hand-write API response interfaces; regenerate schema.d.ts via `npm run gen:types`.
 */

import type { components, operations, paths } from './schema.d.ts';

export type ApiPaths = paths;
export type ApiOperations = operations;
export type ApiSchemas = components['schemas'];

export type HealthResponse = ApiSchemas['HealthResponse'];
export type Category = ApiSchemas['CategoryOut'];
export type Tag = ApiSchemas['TagOut'];
export type PostMedia = ApiSchemas['PostMediaOut'];
export type PostSummary = ApiSchemas['PostSummaryOut'];
export type PostDetail = ApiSchemas['PostDetailOut'];
export type PostFeedPage = ApiSchemas['PostFeedPageOut'];
export type Taxonomy = ApiSchemas['TaxonomyOut'];
export type OnThisDayResponse = ApiSchemas['OnThisDayResponseOut'];
export type SearchResponse = ApiSchemas['SearchResponseOut'];
export type ApiErrorPayload = ApiSchemas['ErrorOut'];
export type StudioPostSummary = ApiSchemas['StudioPostSummaryOut'];
export type StudioPost = ApiSchemas['StudioPostOut'];
export type StudioPostList = ApiSchemas['StudioPostListOut'];
export type StudioPostCreateInput = ApiSchemas['StudioPostCreateIn'];
export type StudioPostUpdateInput = ApiSchemas['StudioPostUpdateIn'];
export type StudioCategoryCreateInput = ApiSchemas['StudioCategoryCreateIn'];
export type StudioTagCreateInput = ApiSchemas['StudioTagCreateIn'];
export type PresignMediaInput = ApiSchemas['PresignMediaIn'];
export type PresignMediaResponse = ApiSchemas['PresignMediaOut'];
export type PostMediaCreateInput = ApiSchemas['PostMediaCreateIn'];

export type ListPostsQuery = NonNullable<ApiOperations['list_posts']['parameters']['query']>;
export type ListOnThisDayQuery = NonNullable<
	ApiOperations['list_on_this_day']['parameters']['query']
>;
export type SearchPostsQuery = ApiOperations['search_posts']['parameters']['query'];
export type StudioListPostsQuery = NonNullable<
	ApiOperations['studio_list_posts']['parameters']['query']
>;

export class ApiError extends Error {
	readonly status: number;
	readonly detail: string;
	readonly url: string;

	constructor(status: number, detail: string, url: string) {
		super(`API request failed (${status}): ${detail}`);
		this.name = 'ApiError';
		this.status = status;
		this.detail = detail;
		this.url = url;
	}
}

export interface ResolveApiBaseUrlOptions {
	baseUrl?: string;
	platformEnv?: App.Platform['env'];
}

export interface ApiClientOptions extends ResolveApiBaseUrlOptions {
	fetch?: typeof globalThis.fetch;
	headers?: HeadersInit;
}

const DEFAULT_API_BASE_URL = 'http://localhost:8000/api';

function readProcessEnv(key: string): string | undefined {
	const proc = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process;
	const value = proc?.env?.[key];
	return value && value.trim().length > 0 ? value.trim() : undefined;
}

export function resolveApiBaseUrl(options?: ResolveApiBaseUrlOptions): string {
	const candidate =
		options?.baseUrl?.trim() ||
		options?.platformEnv?.INTERNAL_API_URL?.trim() ||
		options?.platformEnv?.PUBLIC_API_URL?.trim() ||
		readProcessEnv('INTERNAL_API_URL') ||
		readProcessEnv('PUBLIC_API_URL') ||
		DEFAULT_API_BASE_URL;

	return candidate.replace(/\/+$/, '');
}

export function buildApiUrl(
	baseUrl: string,
	path: string,
	query?: Record<string, string | number | boolean | null | undefined>
): string {
	const normalizedBase = baseUrl.replace(/\/+$/, '');
	const normalizedPath =
		normalizedBase.endsWith('/api') && path.startsWith('/api/') ? path.slice(4) : path;

	const params = new URLSearchParams();
	if (query) {
		for (const [key, value] of Object.entries(query)) {
			if (value !== undefined && value !== null && value !== '') {
				params.set(key, String(value));
			}
		}
	}

	const queryString = params.toString();
	return queryString
		? `${normalizedBase}${normalizedPath}?${queryString}`
		: `${normalizedBase}${normalizedPath}`;
}

async function parseErrorDetail(response: Response): Promise<string> {
	const contentType = response.headers.get('content-type') ?? '';
	if (contentType.includes('application/json')) {
		try {
			const payload = (await response.json()) as Partial<ApiErrorPayload>;
			if (typeof payload.detail === 'string' && payload.detail.trim().length > 0) {
				return payload.detail;
			}
		} catch {
			// Fall back to HTTP status text when JSON parsing fails.
		}
	}
	return response.statusText || `HTTP ${response.status}`;
}

export function createApiClient(options: ApiClientOptions = {}) {
	const baseUrl = resolveApiBaseUrl(options);
	const fetchImpl = options.fetch ?? globalThis.fetch;
	const defaultHeaders = options.headers;

	async function requestJson<T>(
		path: string,
		query?: Record<string, string | number | boolean | null | undefined>,
		init?: RequestInit
	): Promise<T> {
		const url = buildApiUrl(baseUrl, path, query);
		const headers = new Headers(defaultHeaders);
		headers.set('Accept', 'application/json');
		if (init?.headers) {
			new Headers(init.headers).forEach((value, key) => {
				headers.set(key, value);
			});
		}

		const response = await fetchImpl(url, {
			...init,
			method: init?.method ?? 'GET',
			headers
		});

		if (!response.ok) {
			const detail = await parseErrorDetail(response);
			throw new ApiError(response.status, detail, url);
		}

		return (await response.json()) as T;
	}

	return {
		baseUrl,

		getHealth(init?: RequestInit): Promise<HealthResponse> {
			return requestJson<HealthResponse>('/api/health', undefined, init);
		},

		listPosts(query?: ListPostsQuery, init?: RequestInit): Promise<PostFeedPage> {
			return requestJson<PostFeedPage>('/api/posts/', query, init);
		},

		getPost(slug: string, init?: RequestInit): Promise<PostDetail> {
			const encodedSlug = encodeURIComponent(slug);
			return requestJson<PostDetail>(`/api/posts/${encodedSlug}/`, undefined, init);
		},

		listTaxonomy(init?: RequestInit): Promise<Taxonomy> {
			return requestJson<Taxonomy>('/api/taxonomy/', undefined, init);
		},

		listOnThisDay(
			query?: ListOnThisDayQuery,
			init?: RequestInit
		): Promise<OnThisDayResponse> {
			return requestJson<OnThisDayResponse>('/api/on-this-day/', query, init);
		},

		searchPosts(query: SearchPostsQuery, init?: RequestInit): Promise<SearchResponse> {
			return requestJson<SearchResponse>('/api/search/', query, init);
		},

		studioListPosts(query?: StudioListPostsQuery, init?: RequestInit): Promise<StudioPostList> {
			return requestJson<StudioPostList>('/api/studio/posts/', query, init);
		},

		studioGetPost(postId: number, init?: RequestInit): Promise<StudioPost> {
			return requestJson<StudioPost>(`/api/studio/posts/${postId}/`, undefined, init);
		}
	};
}

export type DigitalGardenApiClient = ReturnType<typeof createApiClient>;
