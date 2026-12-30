/* Client-side EXIF scrubber, BlurHash encoder, and direct-to-R2 dropzone for Django Admin. */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root && typeof root === "object") {
    root.DigitalGardenR2Uploader = api;
  }
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", function () {
        api.initAllDropzones(document);
      });
    } else {
      api.initAllDropzones(document);
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const BASE83_CHARS =
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz#$%*+,-.:;=?@[]^_{|}~";

  const ALLOWED_INPUT_TYPES = new Set([
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/avif",
  ]);

  const DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
  const BLURHASH_SAMPLE_SIZE = 32;
  const BLURHASH_COMPONENTS_X = 4;
  const BLURHASH_COMPONENTS_Y = 3;

  function sRGBToLinear(value) {
    const v = value / 255;
    if (v <= 0.04045) {
      return v / 12.92;
    }
    return Math.pow((v + 0.055) / 1.055, 2.4);
  }

  function linearToSRGB(value) {
    const v = Math.max(0, Math.min(1, value));
    if (v <= 0.0031308) {
      return Math.trunc(v * 12.92 * 255 + 0.5);
    }
    return Math.trunc((1.055 * Math.pow(v, 1 / 2.4) - 0.055) * 255 + 0.5);
  }

  function signPow(val, exp) {
    return Math.sign(val) * Math.pow(Math.abs(val), exp);
  }

  function encode83(value, length) {
    let result = "";
    for (let i = 1; i <= length; i += 1) {
      const digit = Math.floor(value / Math.pow(83, length - i)) % 83;
      result += BASE83_CHARS[digit];
    }
    return result;
  }

  function encodeDC(rgb) {
    const r = linearToSRGB(rgb[0]);
    const g = linearToSRGB(rgb[1]);
    const b = linearToSRGB(rgb[2]);
    return (r << 16) + (g << 8) + b;
  }

  function encodeAC(rgb, maximumValue) {
    const quantR = Math.max(
      0,
      Math.min(18, Math.floor(signPow(rgb[0] / maximumValue, 0.5) * 9 + 9.5))
    );
    const quantG = Math.max(
      0,
      Math.min(18, Math.floor(signPow(rgb[1] / maximumValue, 0.5) * 9 + 9.5))
    );
    const quantB = Math.max(
      0,
      Math.min(18, Math.floor(signPow(rgb[2] / maximumValue, 0.5) * 9 + 9.5))
    );
    return quantR * 19 * 19 + quantG * 19 + quantB;
  }

  function multiplyBasisFunction(pixels, width, height, xComponent, yComponent) {
    let r = 0;
    let g = 0;
    let b = 0;
    const normalisation = xComponent === 0 && yComponent === 0 ? 1 : 2;
    const bytesPerRow = width * 4;

    for (let x = 0; x < width; x += 1) {
      const cosX = Math.cos((Math.PI * xComponent * x) / width);
      for (let y = 0; y < height; y += 1) {
        const basis = cosX * Math.cos((Math.PI * yComponent * y) / height);
        const offset = y * bytesPerRow + x * 4;
        r += basis * sRGBToLinear(pixels[offset]);
        g += basis * sRGBToLinear(pixels[offset + 1]);
        b += basis * sRGBToLinear(pixels[offset + 2]);
      }
    }

    const scale = normalisation / (width * height);
    return [r * scale, g * scale, b * scale];
  }

  function encodeBlurHash(
    pixels,
    width,
    height,
    componentX = BLURHASH_COMPONENTS_X,
    componentY = BLURHASH_COMPONENTS_Y
  ) {
    if (componentX < 1 || componentX > 9 || componentY < 1 || componentY > 9) {
      throw new Error("BlurHash must have between 1 and 9 components.");
    }
    if (width * height * 4 !== pixels.length) {
      throw new Error("Pixel buffer length does not match width * height * 4.");
    }

    const factors = [];
    for (let y = 0; y < componentY; y += 1) {
      for (let x = 0; x < componentX; x += 1) {
        factors.push(multiplyBasisFunction(pixels, width, height, x, y));
      }
    }

    const dc = factors[0];
    const ac = factors.slice(1);
    let hash = encode83(componentX - 1 + (componentY - 1) * 9, 1);

    let maximumValue;
    if (ac.length > 0) {
      let actualMaximumValue = 0;
      for (let i = 0; i < ac.length; i += 1) {
        actualMaximumValue = Math.max(
          actualMaximumValue,
          Math.abs(ac[i][0]),
          Math.abs(ac[i][1]),
          Math.abs(ac[i][2])
        );
      }
      const quantisedMaximumValue = Math.max(
        0,
        Math.min(82, Math.floor(actualMaximumValue * 166 - 0.5))
      );
      maximumValue = (quantisedMaximumValue + 1) / 166;
      hash += encode83(quantisedMaximumValue, 1);
    } else {
      maximumValue = 1;
      hash += encode83(0, 1);
    }

    hash += encode83(encodeDC(dc), 4);
    for (let i = 0; i < ac.length; i += 1) {
      hash += encode83(encodeAC(ac[i], maximumValue), 2);
    }
    return hash;
  }

  function readAscii(view, start, length) {
    let out = "";
    const end = Math.min(view.byteLength, start + length);
    for (let i = start; i < end; i += 1) {
      const byte = view.getUint8(i);
      if (byte === 0) {
        break;
      }
      if (byte >= 32 && byte <= 126) {
        out += String.fromCharCode(byte);
      }
    }
    return out.trim();
  }

  function readRational(view, offset, littleEndian) {
    if (offset < 0 || offset + 8 > view.byteLength) {
      return null;
    }
    const numerator = view.getUint32(offset, littleEndian);
    const denominator = view.getUint32(offset + 4, littleEndian);
    if (!denominator) {
      return null;
    }
    return { numerator, denominator, value: numerator / denominator };
  }

  function formatShutterSpeed(rational) {
    if (!rational || rational.value <= 0) {
      return null;
    }
    if (rational.value >= 1) {
      const rounded = Math.round(rational.value * 10) / 10;
      return `${rounded}s`;
    }
    const reciprocal = Math.round(1 / rational.value);
    if (reciprocal <= 0) {
      return null;
    }
    return `1/${reciprocal}`;
  }

  function readIfdEntries(view, tiffStart, ifdOffset, littleEndian) {
    const dirStart = tiffStart + ifdOffset;
    if (dirStart < tiffStart || dirStart + 2 > view.byteLength) {
      return [];
    }
    const count = view.getUint16(dirStart, littleEndian);
    const entries = [];
    for (let i = 0; i < count; i += 1) {
      const entryOffset = dirStart + 2 + i * 12;
      if (entryOffset + 12 > view.byteLength) {
        break;
      }
      entries.push({
        tag: view.getUint16(entryOffset, littleEndian),
        type: view.getUint16(entryOffset + 2, littleEndian),
        count: view.getUint32(entryOffset + 4, littleEndian),
        valueOffsetField: entryOffset + 8,
      });
    }
    return entries;
  }

  function readIfdString(view, tiffStart, entry, littleEndian) {
    if (entry.type !== 2 || entry.count === 0) {
      return "";
    }
    const dataOffset =
      entry.count <= 4
        ? entry.valueOffsetField
        : tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
    if (dataOffset < tiffStart || dataOffset >= view.byteLength) {
      return "";
    }
    return readAscii(view, dataOffset, entry.count);
  }

  function readIfdRational(view, tiffStart, entry, littleEndian) {
    if (entry.type !== 5 || entry.count === 0) {
      return null;
    }
    const dataOffset = tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
    return readRational(view, dataOffset, littleEndian);
  }

  function readIfdInt(view, tiffStart, entry, littleEndian) {
    if (entry.count === 0) {
      return null;
    }
    if (entry.type === 3) {
      const offset =
        entry.count <= 2
          ? entry.valueOffsetField
          : tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
      if (offset + 2 > view.byteLength) {
        return null;
      }
      return view.getUint16(offset, littleEndian);
    }
    if (entry.type === 4) {
      const offset =
        entry.count === 1
          ? entry.valueOffsetField
          : tiffStart + view.getUint32(entry.valueOffsetField, littleEndian);
      if (offset + 4 > view.byteLength) {
        return null;
      }
      return view.getUint32(offset, littleEndian);
    }
    return null;
  }

  /**
   * Extract ONLY allowlisted non-sensitive exposure metadata from JPEG EXIF APP1.
   * Explicitly ignores GPS IFD (0x8825), timestamps, owner/artist fields, and serial numbers.
   */
  function extractSafeExifMetadata(arrayBuffer) {
    if (!(arrayBuffer instanceof ArrayBuffer) || arrayBuffer.byteLength < 12) {
      return null;
    }
    const view = new DataView(arrayBuffer);
    if (view.getUint16(0, false) !== 0xffd8) {
      return null;
    }

    let offset = 2;
    while (offset + 4 <= view.byteLength) {
      if (view.getUint8(offset) !== 0xff) {
        break;
      }
      const marker = view.getUint16(offset, false);
      offset += 2;

      if (marker === 0xffda || marker === 0xffd9) {
        break;
      }
      if (offset + 2 > view.byteLength) {
        break;
      }
      const segmentLength = view.getUint16(offset, false);
      if (segmentLength < 2 || offset + segmentLength > view.byteLength) {
        break;
      }

      if (marker === 0xffe1 && segmentLength >= 16) {
        const headerStart = offset + 2;
        const exifHeader = readAscii(view, headerStart, 4);
        if (
          exifHeader === "Exif" &&
          view.getUint16(headerStart + 4, false) === 0x0000
        ) {
          const tiffStart = headerStart + 6;
          if (tiffStart + 8 > view.byteLength) {
            return null;
          }
          const byteOrder = view.getUint16(tiffStart, false);
          let littleEndian;
          if (byteOrder === 0x4949) {
            littleEndian = true;
          } else if (byteOrder === 0x4d4d) {
            littleEndian = false;
          } else {
            return null;
          }
          if (view.getUint16(tiffStart + 2, littleEndian) !== 42) {
            return null;
          }
          const ifd0Offset = view.getUint32(tiffStart + 4, littleEndian);
          const ifd0Entries = readIfdEntries(view, tiffStart, ifd0Offset, littleEndian);

          const metadata = {};
          let exifIfdOffset = null;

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
            const exifEntries = readIfdEntries(
              view,
              tiffStart,
              exifIfdOffset,
              littleEndian
            );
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

  function sanitizeAltText(rawName) {
    const stem = String(rawName || "image")
      .replace(/^.*[\\/]/, "")
      .replace(/\.[^.]+$/, "")
      .replace(/[-_]+/g, " ")
      .replace(/[\[\]()]/g, "")
      .replace(/\s+/g, " ")
      .trim();
    return (stem || "image").slice(0, 300);
  }

  function formatMarkdownImage(altText, publicUrl) {
    const safeAlt = String(altText || "image").replace(/[\[\]]/g, "").trim() || "image";
    return `![${safeAlt}](${publicUrl})`;
  }

  function insertMarkdownAtCursor(textarea, markdownSnippet) {
    const value = textarea.value || "";
    const start =
      typeof textarea.selectionStart === "number"
        ? textarea.selectionStart
        : value.length;
    const end =
      typeof textarea.selectionEnd === "number" ? textarea.selectionEnd : start;

    const before = value.slice(0, start);
    const after = value.slice(end);
    const prefix = before.length > 0 && !before.endsWith("\n") ? "\n\n" : "";
    const suffix = after.length > 0 && !after.startsWith("\n") ? "\n\n" : "\n";
    const inserted = `${prefix}${markdownSnippet}${suffix}`;

    textarea.value = `${before}${inserted}${after}`;
    const newCursor = before.length + inserted.length;
    if (typeof textarea.setSelectionRange === "function") {
      textarea.setSelectionRange(newCursor, newCursor);
    }
    if (typeof textarea.dispatchEvent === "function" && typeof Event === "function") {
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    }
    return textarea.value;
  }

  function getCsrfToken(doc) {
    const targetDoc = doc || (typeof document !== "undefined" ? document : null);
    if (!targetDoc) {
      return "";
    }
    const cookieSource = targetDoc.cookie || "";
    const parts = cookieSource.split(";");
    for (const part of parts) {
      const trimmed = part.trim();
      if (trimmed.startsWith("csrftoken=")) {
        return decodeURIComponent(trimmed.slice("csrftoken=".length));
      }
    }
    const input = targetDoc.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : "";
  }

  function canvasToBlob(canvas, mimeType, quality) {
    return new Promise(function (resolve, reject) {
      canvas.toBlob(
        function (blob) {
          if (blob) {
            resolve(blob);
          } else {
            reject(new Error(`Browser failed to encode canvas as ${mimeType}.`));
          }
        },
        mimeType,
        quality
      );
    });
  }

  async function decodeImageSource(file) {
    if (typeof createImageBitmap === "function") {
      const bitmap = await createImageBitmap(file);
      return {
        source: bitmap,
        width: bitmap.width,
        height: bitmap.height,
        cleanup: function () {
          if (typeof bitmap.close === "function") {
            bitmap.close();
          }
        },
      };
    }

    const objectUrl = URL.createObjectURL(file);
    return new Promise(function (resolve, reject) {
      const img = new Image();
      img.onload = function () {
        resolve({
          source: img,
          width: img.naturalWidth || img.width,
          height: img.naturalHeight || img.height,
          cleanup: function () {
            URL.revokeObjectURL(objectUrl);
          },
        });
      };
      img.onerror = function () {
        URL.revokeObjectURL(objectUrl);
        reject(new Error("Unable to decode image in browser."));
      };
      img.src = objectUrl;
    });
  }

  /**
   * Re-encode the image through a clean HTML5 Canvas to strip 100% of binary EXIF/GPS/serial
   * metadata, and compute its Zero-CLS BlurHash and pixel dimensions.
   */
  async function scrubImageAndComputeBlurHash(file) {
    const decoded = await decodeImageSource(file);
    try {
      const width = decoded.width;
      const height = decoded.height;
      if (!width || !height) {
        throw new Error("Decoded image has invalid dimensions.");
      }

      const fullCanvas = document.createElement("canvas");
      fullCanvas.width = width;
      fullCanvas.height = height;
      const fullCtx = fullCanvas.getContext("2d");
      if (!fullCtx) {
        throw new Error("Canvas 2D context unavailable.");
      }
      fullCtx.drawImage(decoded.source, 0, 0, width, height);

      const sampleCanvas = document.createElement("canvas");
      sampleCanvas.width = BLURHASH_SAMPLE_SIZE;
      sampleCanvas.height = BLURHASH_SAMPLE_SIZE;
      const sampleCtx = sampleCanvas.getContext("2d");
      if (!sampleCtx) {
        throw new Error("Canvas 2D context unavailable for BlurHash.");
      }
      sampleCtx.drawImage(
        decoded.source,
        0,
        0,
        BLURHASH_SAMPLE_SIZE,
        BLURHASH_SAMPLE_SIZE
      );
      const imageData = sampleCtx.getImageData(
        0,
        0,
        BLURHASH_SAMPLE_SIZE,
        BLURHASH_SAMPLE_SIZE
      );
      const blurhash = encodeBlurHash(
        imageData.data,
        BLURHASH_SAMPLE_SIZE,
        BLURHASH_SAMPLE_SIZE,
        BLURHASH_COMPONENTS_X,
        BLURHASH_COMPONENTS_Y
      );

      let targetMime = file.type === "image/png" ? "image/png" : "image/webp";
      let quality = targetMime === "image/png" ? undefined : 0.88;
      let scrubbedBlob = await canvasToBlob(fullCanvas, targetMime, quality);

      if (targetMime === "image/webp" && scrubbedBlob.type !== "image/webp") {
        targetMime = "image/jpeg";
        scrubbedBlob = await canvasToBlob(fullCanvas, targetMime, 0.9);
      }

      return {
        blob: scrubbedBlob,
        contentType: scrubbedBlob.type || targetMime,
        width,
        height,
        blurhash,
      };
    } finally {
      decoded.cleanup();
    }
  }

  async function parseJsonError(response, fallbackMessage) {
    try {
      const payload = await response.json();
      if (payload && typeof payload.detail === "string") {
        return payload.detail;
      }
    } catch (_err) {
      // Ignore non-JSON error bodies and fall back to status text.
    }
    return `${fallbackMessage} (HTTP ${response.status})`;
  }

  function injectStylesOnce(doc) {
    if (doc.getElementById("dg-r2-uploader-styles")) {
      return;
    }
    const style = doc.createElement("style");
    style.id = "dg-r2-uploader-styles";
    style.textContent = [
      ".r2-uploader-wrapper { display: flex; flex-direction: column; gap: 10px; max-width: 960px; }",
      ".r2-uploader-dropzone { border: 2px dashed var(--border-color, #999); border-radius: 6px; padding: 14px 16px; background: var(--darkened-bg, rgba(0, 0, 0, 0.03)); transition: border-color 120ms ease, background-color 120ms ease; }",
      ".r2-uploader-dropzone.is-dragover { border-color: var(--primary, #417690); background: rgba(65, 118, 144, 0.08); }",
      ".r2-uploader-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }",
      ".r2-uploader-btn { cursor: pointer; padding: 6px 12px; border-radius: 4px; border: 1px solid var(--border-color, #999); background: var(--button-bg, #417690); color: var(--button-fg, #fff); font-weight: 600; }",
      ".r2-uploader-btn:hover { background: var(--button-hover-bg, #205067); }",
      ".r2-uploader-hint { font-size: 12px; opacity: 0.85; }",
      ".r2-uploader-status { margin-top: 8px; font-size: 12px; font-family: monospace; min-height: 16px; }",
      ".r2-uploader-status.is-error { color: var(--error-fg, #ba2121); }",
      ".r2-uploader-uploads { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }",
      ".r2-uploader-item { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding: 6px 10px; border: 1px solid var(--border-color, #ccc); border-radius: 4px; font-size: 12px; }",
      ".r2-uploader-cover-btn { cursor: pointer; padding: 3px 8px; font-size: 11px; border-radius: 4px; border: 1px solid var(--border-color, #888); background: transparent; color: inherit; }",
    ].join("\n");
    doc.head.appendChild(style);
  }

  function formatExposureSummary(meta) {
    if (!meta) return "";
    const parts = [];
    if (meta.focal_length_mm) parts.push(`${meta.focal_length_mm}mm`);
    if (meta.aperture_f) parts.push(`f/${meta.aperture_f}`);
    if (meta.shutter_speed) parts.push(meta.shutter_speed);
    if (meta.iso) parts.push(`ISO ${meta.iso}`);
    return parts.join(" · ");
  }

  function bindDropzone(dropzone) {
    if (dropzone.dataset.r2Bound === "true") {
      return;
    }
    dropzone.dataset.r2Bound = "true";

    const textareaId = dropzone.dataset.textareaId;
    const textarea = textareaId ? document.getElementById(textareaId) : null;
    if (!textarea) {
      return;
    }

    const presignUrl = dropzone.dataset.presignUrl || "/api/media/presign/";
    const registerUrl = dropzone.dataset.registerUrl || "/api/media/";
    const maxBytes =
      Number(dropzone.dataset.maxUploadBytes) || DEFAULT_MAX_UPLOAD_BYTES;
    const postIdRaw = dropzone.dataset.postId;
    const postId = postIdRaw ? Number(postIdRaw) : null;

    const fileInput = dropzone.querySelector("[data-r2-file-input]");
    const pickButton = dropzone.querySelector("[data-r2-pick-btn]");
    const statusEl = dropzone.querySelector("[data-r2-status]");
    const uploadsList = dropzone.querySelector("[data-r2-uploads]");

    function setStatus(message, isError) {
      if (!statusEl) return;
      statusEl.textContent = message;
      statusEl.classList.toggle("is-error", Boolean(isError));
    }

    function appendUploadedItem(media, exposureSummary) {
      if (!uploadsList) return;
      const row = document.createElement("div");
      row.className = "r2-uploader-item";

      const info = document.createElement("span");
      const metaSuffix = exposureSummary ? ` · ${exposureSummary}` : "";
      info.textContent = `${media.width}×${media.height} · ${media.blurhash}${metaSuffix}`;
      row.appendChild(info);

      const coverBtn = document.createElement("button");
      coverBtn.type = "button";
      coverBtn.className = "r2-uploader-cover-btn";
      coverBtn.textContent = "Set as cover";
      coverBtn.addEventListener("click", function () {
        const coverUrlField = document.getElementById("id_cover_image_url");
        const coverBlurField = document.getElementById("id_cover_blurhash");
        if (coverUrlField) {
          coverUrlField.value = media.public_url;
        }
        if (coverBlurField) {
          coverBlurField.value = media.blurhash;
        }
        setStatus("Updated post cover image URL and BlurHash.", false);
      });
      row.appendChild(coverBtn);
      uploadsList.appendChild(row);
    }

    async function handleFile(file) {
      if (!ALLOWED_INPUT_TYPES.has(file.type)) {
        throw new Error(
          `Unsupported image format "${file.type || "unknown"}". Use JPEG, PNG, WebP, or AVIF.`
        );
      }

      setStatus(`Scrubbing EXIF metadata from ${file.name}…`, false);
      const rawBuffer = await file.arrayBuffer();
      const cameraMetadata =
        file.type === "image/jpeg" ? extractSafeExifMetadata(rawBuffer) : null;

      const scrubbed = await scrubImageAndComputeBlurHash(file);
      if (scrubbed.blob.size > maxBytes) {
        throw new Error(
          `Scrubbed image (${scrubbed.blob.size} bytes) exceeds limit of ${maxBytes} bytes.`
        );
      }

      const csrfToken = getCsrfToken(document);
      setStatus(`Requesting 60s R2 pre-signed upload URL for ${file.name}…`, false);
      const presignResponse = await fetch(presignUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify({
          filename: file.name,
          content_type: scrubbed.contentType,
          content_length: scrubbed.blob.size,
        }),
      });
      if (!presignResponse.ok) {
        throw new Error(
          await parseJsonError(presignResponse, "Failed to obtain pre-signed upload URL")
        );
      }
      const presignData = await presignResponse.json();

      setStatus(`Uploading EXIF-scrubbed binary directly to Cloudflare R2…`, false);
      const putResponse = await fetch(presignData.upload_url, {
        method: "PUT",
        headers: presignData.required_headers || {
          "Content-Type": scrubbed.contentType,
        },
        body: scrubbed.blob,
      });
      if (!putResponse.ok) {
        throw new Error(`Direct R2 upload failed (HTTP ${putResponse.status}).`);
      }

      setStatus(`Recording Zero-CLS dimensions and BlurHash in Post_Media…`, false);
      const altText = sanitizeAltText(file.name);
      const registerResponse = await fetch(registerUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify({
          post_id: Number.isInteger(postId) && postId > 0 ? postId : null,
          r2_object_key: presignData.r2_object_key,
          width: scrubbed.width,
          height: scrubbed.height,
          blurhash: scrubbed.blurhash,
          alt_text: altText,
          camera_metadata_json: cameraMetadata,
        }),
      });
      if (!registerResponse.ok) {
        throw new Error(
          await parseJsonError(registerResponse, "Failed to register Post_Media metadata")
        );
      }
      const savedMedia = await registerResponse.json();

      const snippet = formatMarkdownImage(altText, savedMedia.public_url);
      insertMarkdownAtCursor(textarea, snippet);
      appendUploadedItem(savedMedia, formatExposureSummary(cameraMetadata));
      setStatus(`Uploaded ${file.name} and inserted Markdown image.`, false);
    }

    async function handleFileList(files) {
      const imageFiles = Array.from(files || []).filter(function (item) {
        return item && item.type && item.type.startsWith("image/");
      });
      if (imageFiles.length === 0) {
        setStatus("No supported image files detected.", true);
        return;
      }
      for (const file of imageFiles) {
        try {
          await handleFile(file);
        } catch (err) {
          setStatus(err instanceof Error ? err.message : String(err), true);
          break;
        }
      }
    }

    if (pickButton && fileInput) {
      pickButton.addEventListener("click", function () {
        fileInput.click();
      });
      fileInput.addEventListener("change", function () {
        if (fileInput.files && fileInput.files.length > 0) {
          handleFileList(fileInput.files).finally(function () {
            fileInput.value = "";
          });
        }
      });
    }

    function onDragOver(event) {
      event.preventDefault();
      dropzone.classList.add("is-dragover");
    }

    function onDragLeave(event) {
      event.preventDefault();
      dropzone.classList.remove("is-dragover");
    }

    function onDrop(event) {
      event.preventDefault();
      dropzone.classList.remove("is-dragover");
      if (event.dataTransfer && event.dataTransfer.files.length > 0) {
        handleFileList(event.dataTransfer.files);
      }
    }

    dropzone.addEventListener("dragover", onDragOver);
    dropzone.addEventListener("dragleave", onDragLeave);
    dropzone.addEventListener("drop", onDrop);

    textarea.addEventListener("dragover", onDragOver);
    textarea.addEventListener("dragleave", onDragLeave);
    textarea.addEventListener("drop", onDrop);
    textarea.addEventListener("paste", function (event) {
      const items = event.clipboardData && event.clipboardData.items;
      if (!items) return;
      const pastedImages = [];
      for (const item of items) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) pastedImages.push(blob);
        }
      }
      if (pastedImages.length > 0) {
        event.preventDefault();
        handleFileList(pastedImages);
      }
    });
  }

  function initAllDropzones(doc) {
    const targetDoc = doc || (typeof document !== "undefined" ? document : null);
    if (!targetDoc) {
      return;
    }
    injectStylesOnce(targetDoc);
    const dropzones = targetDoc.querySelectorAll("[data-r2-dropzone]");
    for (const dropzone of dropzones) {
      bindDropzone(dropzone);
    }
  }

  return {
    encodeBlurHash,
    extractSafeExifMetadata,
    formatMarkdownImage,
    getCsrfToken,
    initAllDropzones,
    insertMarkdownAtCursor,
    sanitizeAltText,
    scrubImageAndComputeBlurHash,
  };
});
