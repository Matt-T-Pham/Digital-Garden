/**
 * Pure helpers for chronological Year/Month archive grouping, timezone-safe local date
 * formatting, Cloudflare edge s-maxage Cache-Control headers, and RSS 2.0 / Sitemap XML.
 */

import type { PostSummary } from '#lib/api/client.ts';

export const EDGE_CACHE_HEADERS = {
	TIMELINE: 'public, max-age=60, s-maxage=300, stale-while-revalidate=86400',
	POST_DETAIL: 'public, max-age=120, s-maxage=600, stale-while-revalidate=86400',
	ON_THIS_DAY: 'public, max-age=60, s-maxage=300, stale-while-revalidate=86400',
	SYNDICATION: 'public, max-age=300, s-maxage=900, stale-while-revalidate=86400'
} as const;

export const CDN_CACHE_HEADERS = {
	TIMELINE: 'public, max-age=300, stale-while-revalidate=86400, stale-if-error=86400',
	SEARCH: 'public, max-age=60, stale-while-revalidate=600, stale-if-error=3600',
	POST_DETAIL: 'public, max-age=600, stale-while-revalidate=86400, stale-if-error=86400',
	ON_THIS_DAY: 'public, max-age=300, stale-while-revalidate=86400, stale-if-error=86400',
	SYNDICATION: 'public, max-age=900, stale-while-revalidate=86400, stale-if-error=86400'
} as const;

export const NO_STORE_CACHE_HEADERS = {
	'cache-control': 'no-store'
} as const;

const MONTH_NAMES = [
	'January',
	'February',
	'March',
	'April',
	'May',
	'June',
	'July',
	'August',
	'September',
	'October',
	'November',
	'December'
] as const;

const MONTH_SHORT_NAMES = [
	'Jan',
	'Feb',
	'Mar',
	'Apr',
	'May',
	'Jun',
	'Jul',
	'Aug',
	'Sep',
	'Oct',
	'Nov',
	'Dec'
] as const;

export interface TimelineMonthGroup {
	key: string;
	year: number;
	month: number;
	monthLabel: string;
	posts: PostSummary[];
}

export interface TimelineYearGroup {
	year: number;
	months: TimelineMonthGroup[];
}

export function parseIsoLocalDate(
	isoDate: string
): { year: number; month: number; day: number } | null {
	const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
	if (!match) {
		return null;
	}
	const year = Number.parseInt(match[1], 10);
	const month = Number.parseInt(match[2], 10);
	const day = Number.parseInt(match[3], 10);
	if (month < 1 || month > 12 || day < 1 || day > 31) {
		return null;
	}
	return { year, month, day };
}

export function formatLocalDate(isoDate: string): string {
	const parsed = parseIsoLocalDate(isoDate);
	if (!parsed) {
		return isoDate;
	}
	return `${MONTH_SHORT_NAMES[parsed.month - 1]} ${parsed.day}, ${parsed.year}`;
}

export function formatMonthDayLabel(monthDay: string): string {
	const match = /^(\d{2})-(\d{2})$/.exec(monthDay.trim());
	if (!match) {
		return monthDay;
	}
	const month = Number.parseInt(match[1], 10);
	const day = Number.parseInt(match[2], 10);
	if (month < 1 || month > 12 || day < 1 || day > 31) {
		return monthDay;
	}
	return `${MONTH_NAMES[month - 1]} ${day}`;
}

export function groupPostsByYearMonth(posts: PostSummary[]): TimelineYearGroup[] {
	const yearMap = new Map<number, Map<number, PostSummary[]>>();

	for (const post of posts) {
		const parsed = parseIsoLocalDate(post.published_local_date);
		const year = parsed?.year ?? 0;
		const month = parsed?.month ?? 1;

		let monthMap = yearMap.get(year);
		if (!monthMap) {
			monthMap = new Map<number, PostSummary[]>();
			yearMap.set(year, monthMap);
		}
		const bucket = monthMap.get(month) ?? [];
		bucket.push(post);
		monthMap.set(month, bucket);
	}

	return Array.from(yearMap.entries())
		.sort(([yearA], [yearB]) => yearB - yearA)
		.map(([year, monthMap]) => ({
			year,
			months: Array.from(monthMap.entries())
				.sort(([monthA], [monthB]) => monthB - monthA)
				.map(([month, monthPosts]) => ({
					key: `${year}-${String(month).padStart(2, '0')}`,
					year,
					month,
					monthLabel: MONTH_NAMES[month - 1] ?? `Month ${month}`,
					posts: monthPosts
				}))
		}));
}

export function escapeXml(value: string): string {
	return value
		.replaceAll('&', '&amp;')
		.replaceAll('<', '&lt;')
		.replaceAll('>', '&gt;')
		.replaceAll('"', '&quot;')
		.replaceAll("'", '&apos;');
}

export function buildRssXml(options: {
	siteOrigin: string;
	title?: string;
	description?: string;
	posts: PostSummary[];
}): string {
	const origin = options.siteOrigin.replace(/\/+$/, '');
	const feedTitle = escapeXml(options.title ?? 'Digital Garden');
	const feedDescription = escapeXml(
		options.description ??
			'A single-tenant personal portfolio and digital garden of engineering notes, dives, and field logs.'
	);
	const feedUrl = `${origin}/rss.xml`;
	const lastBuildDate = new Date(
		options.posts[0]?.published_at ?? Date.now()
	).toUTCString();

	const itemsXml = options.posts
		.map((post) => {
			const postUrl = `${origin}/posts/${encodeURIComponent(post.slug)}`;
			const pubDate = new Date(post.published_at).toUTCString();
			const categoryTags = [
				`<category>${escapeXml(post.category.name)}</category>`,
				...post.tags.map((tag) => `<category>${escapeXml(tag.name)}</category>`)
			].join('');

			return [
				'    <item>',
				`      <title>${escapeXml(post.title)}</title>`,
				`      <link>${escapeXml(postUrl)}</link>`,
				`      <guid isPermaLink="true">${escapeXml(postUrl)}</guid>`,
				`      <pubDate>${escapeXml(pubDate)}</pubDate>`,
				`      <description>${escapeXml(post.excerpt)}</description>`,
				`      ${categoryTags}`,
				'    </item>'
			].join('\n');
		})
		.join('\n');

	return [
		'<?xml version="1.0" encoding="UTF-8"?>',
		'<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
		'  <channel>',
		`    <title>${feedTitle}</title>`,
		`    <link>${escapeXml(origin)}/</link>`,
		`    <description>${feedDescription}</description>`,
		'    <language>en-us</language>',
		`    <lastBuildDate>${escapeXml(lastBuildDate)}</lastBuildDate>`,
		`    <atom:link href="${escapeXml(feedUrl)}" rel="self" type="application/rss+xml" />`,
		itemsXml,
		'  </channel>',
		'</rss>'
	]
		.filter((line) => line.length > 0)
		.join('\n');
}

export function buildSitemapXml(options: {
	siteOrigin: string;
	posts: PostSummary[];
}): string {
	const origin = options.siteOrigin.replace(/\/+$/, '');
	const staticUrls = [
		`  <url>\n    <loc>${escapeXml(origin)}/</loc>\n    <changefreq>daily</changefreq>\n    <priority>1.0</priority>\n  </url>`,
		`  <url>\n    <loc>${escapeXml(origin)}/on-this-day</loc>\n    <changefreq>daily</changefreq>\n    <priority>0.6</priority>\n  </url>`
	];

	const postUrls = options.posts.map((post) => {
		const postUrl = `${origin}/posts/${encodeURIComponent(post.slug)}`;
		const lastmod = post.updated_at.slice(0, 10);
		return [
			'  <url>',
			`    <loc>${escapeXml(postUrl)}</loc>`,
			`    <lastmod>${escapeXml(lastmod)}</lastmod>`,
			'    <changefreq>monthly</changefreq>',
			'    <priority>0.8</priority>',
			'  </url>'
		].join('\n');
	});

	return [
		'<?xml version="1.0" encoding="UTF-8"?>',
		'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
		...staticUrls,
		...postUrls,
		'</urlset>'
	].join('\n');
}
