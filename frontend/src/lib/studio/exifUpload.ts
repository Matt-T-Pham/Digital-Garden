/**
 * Client-side EXIF scrubber, safe exposure telemetry extractor, Wolt 4x3 BlurHash encoder,
 * and direct-to-R2 uploader for /studio.
 * Guarantees GPS coordinates, camera serial numbers, and raw EXIF tags are stripped via Canvas
 * re-encoding before any image bytes leave the browser.
 */

import { encode } from 'blurhash';
import type { PostMedia, PresignMediaResponse } from '#lib/api/client.ts';
import { STUDIO_CSRF_HEADER, STUDIO_CSRF_VALUE } from './proxy.ts';

const ALLOWED_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp', 'image/avif']);
const BLURHASH_SAMPLE_SIZE = 32;
const BLURHASH_COMPONENTS_X = 4;
const BLURHASH_COMPONENTS_Y = 3;
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;

export interface SafeCameraMetadata {
	make?: string;
	model?: string;
	lens_model?: string;
	focal_length_mm?: number;
	aperture_f?: number;
	shutter_speed?: string;
	iso?: number;
}

export interface ScrubbedUploadResult {
	media: PostMedia;
	markdown: string;
}

interface IfdEntry {
	tag: number;
	type: number;
	count: number;
	valueOffsetField: number;
}

function readAscii(view: DataView, start: number, length: number): string {
	let out = '';
	const end = Math.min(view.byteLength, start + length);
	for (let i = start; i < end; i += 1) {
		const byte = view.getUint8(i);
		if (byte === 0) break;
		if (byte >= 32 && byte <= 126) {
			out += String.fromCharCode(byte);
		}
	}
	return out.trim();
}

function readRational(
	view: DataView,
	offset: number,
	littleEndian: boolean
): { numerator: number; denominator: number; value: number } | null {
	if (offset < 0 || offset + 8 > view.byteLength) return null;
	const numerator = view.getUint32(offset, littleEndian);
	const denominator = view.getUint32(offset + 4, littleEndian);
	if (!denominator) return null;
	return { numerator, denominator, value: numerator / denominator };
}

function formatShutterSpeed(rational: { value: number } | null): string | null {
	if (!rational || rational.value <= 0) return null;
	if (rational.value >= 1) {
		return `${Math.round(rational.value * 10) / 10}s`;
	}
	const reciprocal = Math.round(1 / rational.value);
	return reciprocal > 0 ? `1/${reciprocal}` : null;
}

function readIfdEntries(
	view: DataView,
	tiffStart: number,
	ifdOffset: number,
	littleEndian: boolean
): IfdEntry[] {
	const dirStart = tiffStart + ifdOffset;
	if (dirStart < tiffStart || dirStart + 2 > view.byteLength) return [];
	const count = view.getUint16(dirStart, littleEndian);
	const entries: IfdEntry[] = [];
	for (let i = 0; i < count; i += 1) {
		const entryOffset = dirStart + 2 + i * 12;
		if (entryOffset + 12 > view.byteLength) break;
		entries.push({
			tag: view.getUint16(entryOffset, littleEndian),
			type: view.getUint16(entryOffset + 2, littleEndian),
			count: view.getUint32(entryOffset + 4, littleEndian),
			valueOffsetField: entryOffset + 8
		});
	}
	return entries;
}

function readIfdString(
	view: DataView,
	tiffStart: number,
	entry: IfdEntry,
	littleEndian: boolean
): string {
	if (entry.type !== 2 || entry.count === 0) return '';
	const dataOffset =
		entry.count <= 4
			? entry.valueOffsetField
			: tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
	if (dataOffset < tiffStart || dataOffset >= view.byteLength) return '';
	return readAscii(view, dataOffset, entry.count);
}

function readIfdRational(
	view: DataView,
	tiffStart: number,
	entry: IfdEntry,
	littleEndian: boolean
): { value: number } | null {
	if (entry.type !== 5 || entry.count === 0) return null;
	if (entry.valueOffsetField + 4 > view.byteLength) return null;
	const dataOffset = tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
	return readRational(view, dataOffset, littleEndian);
}

function readIfdInt(
	view: DataView,
	tiffStart: number,
	entry: IfdEntry,
	littleEndian: boolean
): number | null {
	if (entry.count === 0) return null;
	if (entry.type === 3) {
		const offset =
			entry.count <= 2
				? entry.valueOffsetField
				: tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
		if (offset < 0 || offset + 2 > view.byteLength) return null;
		return view.getUint16(offset, littleEndian);
	}
	if (entry.type === 4) {
		const offset =
			entry.count === 1
				? entry.valueOffsetField
				: tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
		if (offset < 0 || offset + 4 > view.byteLength) return null;
		return view.getUint32(offset, littleEndian);
	}
	return null;
}

/**
 * Extract ONLY allowlisted non-sensitive exposure metadata from JPEG EXIF APP1.
 * Explicitly ignores GPS IFD (0x8825), timestamps, owner/artist fields, and serial numbers.
 */
export function extractSafeExifMetadata(arrayBuffer: ArrayBuffer): SafeCameraMetadata | null {
	if (!(arrayBuffer instanceof ArrayBuffer) || arrayBuffer.byteLength < 12) {
		return null;
	}
	const view = new DataView(arrayBuffer);
	if (view.getUint16(0, false) !== 0xffd8) {
		return null;
	}

	let offset = 2;
	while (offset + 4 <= view.byteLength) {
		if (view.getUint8(offset) !== 0xff) break;
		const marker = view.getUint16(offset, false);
		offset += 2;

		if (marker === 0xffda || marker === 0xffd9) break;
		if (offset + 2 > view.byteLength) break;
		const segmentLength = view.getUint16(offset, false);
		if (segmentLength < 2 || offset + segmentLength > view.byteLength) break;

		if (marker === 0xffe1 && segmentLength >= 16) {
			const headerStart = offset + 2;
			if (
				readAscii(view, headerStart, 4) === 'Exif' &&
				view.getUint16(headerStart + 4, false) === 0x0000
			) {
				const tiffStart = headerStart + 6;
				if (tiffStart + 8 > view.byteLength) return null;
				const byteOrder = view.getUint16(tiffStart, false);
				const littleEndian = byteOrder === 0x4949 ? true : byteOrder === 0x4d4d ? false : null;
				if (littleEndian === null) return null;
				if (view.getUint16(tiffStart + 2, littleEndian) !== 42) return null;

				const ifd0Offset = view.getUint32(tiffStart + 4, littleEndian);
				const ifd0Entries = readIfdEntries(view, tiffStart, ifd0Offset, littleEndian);
				const metadata: SafeCameraMetadata = {};
				let exifIfdOffset: number | null = null;

				for (const entry of ifd0Entries) {
					if (entry.tag === 0x010f) {
						const make = readIfdString(view, tiffStart, entry, littleEndian);
						if (make) metadata.make = make.slice(0, 80);
					} else if (entry.tag === 0x0110) {
						const model = readIfdString(view, tiffStart, entry, littleEndian);
						if (model) metadata.model = model.slice(0, 120);
					} else if (entry.tag === 0x8769) {
						exifIfdOffset = readIfdInt(view, tiffStart, entry, littleEndian);
					}
				}

				if (exifIfdOffset !== null) {
					const exifEntries = readIfdEntries(view, tiffStart, exifIfdOffset, littleEndian);
					for (const entry of exifEntries) {
						if (entry.tag === 0x829a) {
							const shutter = formatShutterSpeed(
								readIfdRational(view, tiffStart, entry, littleEndian)
							);
							if (shutter) metadata.shutter_speed = shutter;
						} else if (entry.tag === 0x829d) {
							const fNumber = readIfdRational(view, tiffStart, entry, littleEndian);
							if (fNumber && fNumber.value > 0 && fNumber.value <= 128) {
								metadata.aperture_f = Math.round(fNumber.value * 100) / 100;
							}
						} else if (entry.tag === 0x8827) {
							const iso = readIfdInt(view, tiffStart, entry, littleEndian);
							if (iso && iso > 0 && iso <= 4096000) {
								metadata.iso = iso;
							}
						} else if (entry.tag === 0x920a) {
							const focal = readIfdRational(view, tiffStart, entry, littleEndian);
							if (focal && focal.value > 0 && focal.value <= 5000) {
								metadata.focal_length_mm = Math.round(focal.value * 100) / 100;
							}
						} else if (entry.tag === 0xa434) {
							const lens = readIfdString(view, tiffStart, entry, littleEndian);
							if (lens) metadata.lens_model = lens.slice(0, 120);
						}
					}
				}

				return Object.keys(metadata).length > 0 ? metadata : null;
			}
		}

		offset += segmentLength;
	}

	return null;
}

function canvasToBlob(
	canvas: HTMLCanvasElement,
	mimeType: string,
	quality: number
): Promise<Blob | null> {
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
	cameraMetadata: SafeCameraMetadata | null;
}> {
	if (!ALLOWED_MIME_TYPES.has(file.type)) {
		throw new Error(
			`Unsupported image format (${file.type || 'unknown'}). Use JPEG, PNG, WebP, or AVIF.`
		);
	}
	if (file.size > MAX_UPLOAD_BYTES) {
		throw new Error('Image exceeds the 20 MB upload limit.');
	}

	const cameraMetadata =
		file.type === 'image/jpeg' ? extractSafeExifMetadata(await file.arrayBuffer()) : null;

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
		if (blob.size > MAX_UPLOAD_BYTES) {
			throw new Error('Re-encoded image exceeds the 20 MB upload limit.');
		}

		return {
			blob,
			contentType,
			filename: `${deriveSafeBaseName(file.name)}${ext}`,
			width,
			height,
			blurhash,
			cameraMetadata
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
		headers: {
			'Content-Type': 'application/json',
			Accept: 'application/json',
			[STUDIO_CSRF_HEADER]: STUDIO_CSRF_VALUE
		},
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

	// Step 3: Persist Zero-CLS dimensions, BlurHash, and allowlisted exposure metadata in Django.
	const alt = (options.altText ?? deriveSafeBaseName(file.name).replace(/-/g, ' ')).trim();
	const registerRes = await fetch('/api/studio/media', {
		method: 'POST',
		headers: {
			'Content-Type': 'application/json',
			Accept: 'application/json',
			[STUDIO_CSRF_HEADER]: STUDIO_CSRF_VALUE
		},
		body: JSON.stringify({
			post_id: options.postId ?? null,
			r2_object_key: presign.r2_object_key,
			width: scrubbed.width,
			height: scrubbed.height,
			blurhash: scrubbed.blurhash,
			alt_text: alt || null,
			camera_metadata_json: scrubbed.cameraMetadata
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
