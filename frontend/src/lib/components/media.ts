/**
 * Cloudflare Image Transformations URL & responsive srcset helpers for Zero-CLS media delivery
 * and 1200x630 OpenGraph social cards (PRD Sections 6 & 7.4).
 */

export interface CloudflareImageOptions {
	width?: number;
	height?: number;
	fit?: 'scale-down' | 'contain' | 'cover' | 'crop' | 'pad';
	format?: 'auto' | 'avif' | 'webp' | 'jpeg';
	quality?: number;
}

const DEFAULT_RESPONSIVE_WIDTHS = [480, 800, 1200, 1600];

function isTransformableRemoteUrl(rawUrl: string): URL | null {
	try {
		const parsed = new URL(rawUrl);
		if (parsed.protocol !== 'https:') {
			return null;
		}
		const host = parsed.hostname.toLowerCase();
		if (host === 'localhost' || host === '127.0.0.1' || host.endsWith('.local')) {
			return null;
		}
		if (parsed.pathname.startsWith('/cdn-cgi/image/')) {
			return null;
		}
		return parsed;
	} catch {
		return null;
	}
}

export function buildCloudflareImageUrl(
	src: string,
	options: CloudflareImageOptions = {}
): string {
	const parsed = isTransformableRemoteUrl(src);
	if (!parsed) {
		return src;
	}

	const directives: string[] = [];
	if (options.width && options.width > 0) {
		directives.push(`width=${Math.round(options.width)}`);
	}
	if (options.height && options.height > 0) {
		directives.push(`height=${Math.round(options.height)}`);
	}
	if (options.fit) {
		directives.push(`fit=${options.fit}`);
	}
	directives.push(`format=${options.format ?? 'auto'}`);
	directives.push(`quality=${options.quality ?? 85}`);

	const cleanPath = parsed.pathname.replace(/^\/+/, '');
	const suffix = parsed.search ? `${cleanPath}${parsed.search}` : cleanPath;
	return `${parsed.origin}/cdn-cgi/image/${directives.join(',')}/${suffix}`;
}

export function buildCloudflareSrcSet(
	src: string,
	widths: number[] = DEFAULT_RESPONSIVE_WIDTHS,
	maxNaturalWidth?: number
): string | undefined {
	if (!isTransformableRemoteUrl(src)) {
		return undefined;
	}

	const filtered = widths
		.filter((w) => w > 0 && (!maxNaturalWidth || w <= maxNaturalWidth))
		.sort((a, b) => a - b);

	if (maxNaturalWidth && maxNaturalWidth > 0 && !filtered.includes(maxNaturalWidth)) {
		const largestAllowed = Math.min(maxNaturalWidth, Math.max(...widths));
		if (!filtered.includes(largestAllowed)) {
			filtered.push(largestAllowed);
			filtered.sort((a, b) => a - b);
		}
	}

	if (filtered.length === 0) {
		return undefined;
	}

	return filtered
		.map(
			(w) =>
				`${buildCloudflareImageUrl(src, { width: w, fit: 'scale-down', format: 'auto', quality: 85 })} ${w}w`
		)
		.join(', ');
}

export function buildOpenGraphImageUrl(src: string | null | undefined): string | null {
	if (!src || !src.trim()) {
		return null;
	}
	return buildCloudflareImageUrl(src.trim(), {
		width: 1200,
		height: 630,
		fit: 'cover',
		format: 'jpeg',
		quality: 85
	});
}

export function formatCameraMetadata(
	metadata: Record<string, unknown> | null | undefined
): string | null {
	if (!metadata || typeof metadata !== 'object') {
		return null;
	}
	const parts: string[] = [];
	const model = typeof metadata.model === 'string' ? metadata.model.trim() : '';
	const make = typeof metadata.make === 'string' ? metadata.make.trim() : '';
	if (model) {
		parts.push(make && !model.toLowerCase().startsWith(make.toLowerCase()) ? `${make} ${model}` : model);
	}
	if (typeof metadata.focal_length_mm === 'number' && metadata.focal_length_mm > 0) {
		parts.push(`${metadata.focal_length_mm}mm`);
	}
	if (typeof metadata.aperture_f === 'number' && metadata.aperture_f > 0) {
		parts.push(`f/${metadata.aperture_f}`);
	}
	if (typeof metadata.shutter_speed === 'string' && metadata.shutter_speed.trim()) {
		parts.push(metadata.shutter_speed.trim());
	}
	if (typeof metadata.iso === 'number' && metadata.iso > 0) {
		parts.push(`ISO ${metadata.iso}`);
	}
	return parts.length > 0 ? parts.join(' · ') : null;
}
