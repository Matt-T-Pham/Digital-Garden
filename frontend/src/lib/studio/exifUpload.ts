/**
 * Client-side EXIF scrubber, Wolt 4x3 BlurHash encoder, and direct-to-R2 uploader for /studio.
 * Guarantees GPS coordinates, camera serial numbers, and raw EXIF tags are stripped via Canvas
 * re-encoding before any image bytes leave the browser.
 */

import { encode } from 'blurhash';
import type { PostMedia, PresignMediaResponse } from '#lib/api/client.ts';

const ALLOWED_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp', 'image/avif']);
const BLURHASH_SAMPLE_SIZE = 32;
const BLURHASH_COMPONENTS_X = 4;
const BLURHASH_COMPONENTS_Y = 3;
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;

export interface ScrubbedUploadResult {
	media: PostMedia;
	markdown: string;
}

function canvasToBlob(canvas: HTMLCanvasElement, mimeType: string, quality: number): Promise<Blob | null> {
	return new Promise((resolve) => {
		canvas.toBlob((blob) => resolve(blob), mimeType, quality);
	});
}

function deriveSafeBaseName(filename: string): string {
	const stripped = filename.replace(/\.[^/.]+$/, '').trim();
	return stripped.replace(/[^a-zA-Z0-9_-]+/g, '-').replace(/^-+|-+$/g, '') || 'field-photo';
}

export async function scrubExifAndComputeBlurhash(file: File): Promise<{
	blob: Blob;
	contentType: 'image/webp' | 'image/jpeg' | 'image/png';
	filename: string;
	width: number;
	height: number;
	blurhash: string;
}> {
	if (!ALLOWED_MIME_TYPES.has(file.type)) {
		throw new Error(`Unsupported image format (${file.type || 'unknown'}). Use JPEG, PNG, WebP, or AVIF.`);
	}
	if (file.size > MAX_UPLOAD_BYTES) {
		throw new Error('Image exceeds the 20 MB upload limit.');
	}

	const bitmap = await createImageBitmap(file);
	try {
		const width = bitmap.width;
		const height = bitmap.height;
		if (width <= 0 || height <= 0) {
			throw new Error('Image has invalid dimensions.');
		}

		// 1. Re-encode on an offscreen Canvas to guarantee 100% GPS/EXIF/serial metadata stripping.
		const fullCanvas = document.createElement('canvas');
		fullCanvas.width = width;
		fullCanvas.height = height;
		const fullCtx = fullCanvas.getContext('2d');
		if (!fullCtx) {
			throw new Error('Browser Canvas 2D context is unavailable.');
		}
		fullCtx.drawImage(bitmap, 0, 0, width, height);

		// 2. Downsample to 32x32 RGBA to compute a compact 4x3 Wolt BlurHash placeholder.
		const hashCanvas = document.createElement('canvas');
		hashCanvas.width = BLURHASH_SAMPLE_SIZE;
		hashCanvas.height = BLURHASH_SAMPLE_SIZE;
		const hashCtx = hashCanvas.getContext('2d');
		if (!hashCtx) {
			throw new Error('Unable to initialize BlurHash sampling canvas.');
		}
		hashCtx.drawImage(bitmap, 0, 0, BLURHASH_SAMPLE_SIZE, BLURHASH_SAMPLE_SIZE);
		const pixels = hashCtx.getImageData(0, 0, BLURHASH_SAMPLE_SIZE, BLURHASH_SAMPLE_SIZE).data;
		const blurhash = encode(
			pixels,
			BLURHASH_SAMPLE_SIZE,
			BLURHASH_SAMPLE_SIZE,
			BLURHASH_COMPONENTS_X,
			BLURHASH_COMPONENTS_Y
		);

		let blob = await canvasToBlob(fullCanvas, 'image/webp', 0.88);
		let contentType: 'image/webp' | 'image/jpeg' | 'image/png' = 'image/webp';
		let ext = '.webp';
		if (!blob || blob.type !== 'image/webp') {
			blob = await canvasToBlob(fullCanvas, 'image/jpeg', 0.9);
			contentType = 'image/jpeg';
			ext = '.jpg';
		}
		if (!blob) {
			throw new Error('Failed to re-encode image without EXIF metadata.');
		}

		return {
			blob,
			contentType,
			filename: `${deriveSafeBaseName(file.name)}${ext}`,
			width,
			height,
			blurhash
		};
	} finally {
		bitmap.close();
	}
}

export async function uploadScrubbedImageToStudio(
	file: File,
	options: { postId?: number | null; altText?: string } = {}
): Promise<ScrubbedUploadResult> {
	const scrubbed = await scrubExifAndComputeBlurhash(file);

	// Step 1: Request 60-second pre-signed Cloudflare R2 PUT URL via Zero-Trust Studio proxy.
	const presignRes = await fetch('/api/studio/media/presign', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
		body: JSON.stringify({
			filename: scrubbed.filename,
			content_type: scrubbed.contentType,
			content_length: scrubbed.blob.size
		})
	});

	if (!presignRes.ok) {
		const err = (await presignRes.json().catch(() => ({}))) as { detail?: string };
		throw new Error(err.detail ?? `Presign request failed (HTTP ${presignRes.status}).`);
	}
	const presign = (await presignRes.json()) as PresignMediaResponse;

	// Step 2: Upload EXIF-scrubbed image directly to Cloudflare R2.
	const putRes = await fetch(presign.upload_url, {
		method: 'PUT',
		headers: presign.required_headers,
		body: scrubbed.blob
	});
	if (!putRes.ok) {
		throw new Error(`Direct R2 upload failed (HTTP ${putRes.status}).`);
	}

	// Step 3: Persist Zero-CLS dimensions & BlurHash in Django Post_Media.
	const alt = (options.altText ?? deriveSafeBaseName(file.name).replace(/-/g, ' ')).trim();
	const registerRes = await fetch('/api/studio/media', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
		body: JSON.stringify({
			post_id: options.postId ?? null,
			r2_object_key: presign.r2_object_key,
			width: scrubbed.width,
			height: scrubbed.height,
			blurhash: scrubbed.blurhash,
			alt_text: alt || null
		})
	});

	if (!registerRes.ok) {
		const err = (await registerRes.json().catch(() => ({}))) as { detail?: string };
		throw new Error(err.detail ?? `Media registration failed (HTTP ${registerRes.status}).`);
	}

	const media = (await registerRes.json()) as PostMedia;
	const safeAlt = (media.alt_text ?? alt ?? 'Field photo').replace(/[\[\]]/g, '');
	return {
		media,
		markdown: `![${safeAlt}](${media.public_url})`
	};
}
