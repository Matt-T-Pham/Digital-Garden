import { DurableObject } from "cloudflare:workers";

export interface Env {
	BACKEND_CONTAINER: DurableObjectNamespace<BackendContainer>;
	CONTAINER_INSTANCE_TYPE?: string;
	CONTAINER_INACTIVITY_TIMEOUT_MS?: string;
	DJANGO_DEBUG?: string;
	DJANGO_SECRET_KEY?: string;
	DJANGO_ALLOWED_HOSTS?: string;
	DJANGO_CSRF_TRUSTED_ORIGINS?: string;
	DJANGO_SECURE_SSL_REDIRECT?: string;
	GUNICORN_WORKERS?: string;
	GUNICORN_THREADS?: string;
	LITESTREAM_DISABLE?: string;
	LITESTREAM_R2_BUCKET?: string;
	LITESTREAM_R2_ENDPOINT?: string;
	LITESTREAM_ACCESS_KEY_ID?: string;
	LITESTREAM_SECRET_ACCESS_KEY?: string;
	R2_ACCOUNT_ID?: string;
	R2_BUCKET_NAME?: string;
	R2_ACCESS_KEY_ID?: string;
	R2_SECRET_ACCESS_KEY?: string;
	R2_PUBLIC_BASE_URL?: string;
	CF_ACCESS_TEAM_DOMAIN?: string;
	CF_ACCESS_AUD?: string;
	CF_ACCESS_ALLOWED_EMAILS?: string;
	CF_ACCESS_BYPASS_LOCAL?: string;
}

const CONTAINER_PORT = 8000;
const DEFAULT_INACTIVITY_TIMEOUT_MS = 5 * 60 * 1000;
const HEALTH_CHECK_MAX_ATTEMPTS = 150;
const HEALTH_CHECK_INTERVAL_MS = 300;
const SINGLETON_NAME = "digital-garden-backend-singleton";

const PASSTHROUGH_ENV_KEYS = [
	"DJANGO_DEBUG",
	"DJANGO_SECRET_KEY",
	"DJANGO_ALLOWED_HOSTS",
	"DJANGO_CSRF_TRUSTED_ORIGINS",
	"DJANGO_SECURE_SSL_REDIRECT",
	"GUNICORN_WORKERS",
	"GUNICORN_THREADS",
	"LITESTREAM_DISABLE",
	"LITESTREAM_R2_BUCKET",
	"LITESTREAM_R2_ENDPOINT",
	"LITESTREAM_ACCESS_KEY_ID",
	"LITESTREAM_SECRET_ACCESS_KEY",
	"R2_ACCOUNT_ID",
	"R2_BUCKET_NAME",
	"R2_ACCESS_KEY_ID",
	"R2_SECRET_ACCESS_KEY",
	"R2_PUBLIC_BASE_URL",
	"CF_ACCESS_TEAM_DOMAIN",
	"CF_ACCESS_AUD",
	"CF_ACCESS_ALLOWED_EMAILS",
	"CF_ACCESS_BYPASS_LOCAL",
] as const;

type ContainerInstanceType =
	| "lite"
	| "basic"
	| "standard-1"
	| "standard-2"
	| "standard-3"
	| "standard-4";

function parseInactivityTimeout(raw?: string): number {
	const parsed = Number.parseInt(raw ?? "", 10);
	if (Number.isFinite(parsed) && parsed >= 10_000) {
		return parsed;
	}
	return DEFAULT_INACTIVITY_TIMEOUT_MS;
}

function parseInstanceType(raw?: string): ContainerInstanceType {
	switch (raw) {
		case "lite":
		case "basic":
		case "standard-1":
		case "standard-2":
		case "standard-3":
		case "standard-4":
			return raw;
		default:
			return "basic";
	}
}

function buildContainerEnv(env: Env): Record<string, string> {
	const result: Record<string, string> = {};
	for (const key of PASSTHROUGH_ENV_KEYS) {
		const value = env[key];
		if (typeof value === "string" && value.length > 0) {
			result[key] = value;
		}
	}
	return result;
}

export class BackendContainer extends DurableObject<Env> {
	private starting: Promise<void> | undefined;
	private monitoring: Promise<void> | undefined;

	constructor(ctx: DurableObjectState, env: Env) {
		super(ctx, env);
		const container = ctx.container;
		if (container?.running) {
			const timeoutMs = parseInactivityTimeout(env.CONTAINER_INACTIVITY_TIMEOUT_MS);
			void ctx.blockConcurrencyWhile(() => container.setInactivityTimeout(timeoutMs));
			this.observeExit();
		}
	}

	async fetch(request: Request): Promise<Response> {
		this.starting ??= this.startAndWaitForPort().finally(() => {
			this.starting = undefined;
		});
		await this.starting;

		const container = this.ctx.container!;
		const timeoutMs = parseInactivityTimeout(this.env.CONTAINER_INACTIVITY_TIMEOUT_MS);
		await container.setInactivityTimeout(timeoutMs);

		const incomingUrl = new URL(request.url);
		const targetUrl = new URL(request.url);
		targetUrl.protocol = "http:";
		targetUrl.host = "container";

		const headers = new Headers(request.headers);
		if (!headers.has("x-forwarded-host") && incomingUrl.host) {
			headers.set("x-forwarded-host", incomingUrl.host);
		}
		if (!headers.has("x-forwarded-proto")) {
			headers.set("x-forwarded-proto", incomingUrl.protocol.replace(":", "") || "https");
		}
		headers.delete("host");

		const forwarded = new Request(targetUrl, {
			method: request.method,
			headers,
			body: request.body,
			redirect: "manual",
		});

		return container.getTcpPort(CONTAINER_PORT).fetch(forwarded);
	}

	private async startAndWaitForPort(): Promise<void> {
		const container = this.ctx.container!;
		if (!container.running) {
			container.start({
				image: container.images.base,
				instance: parseInstanceType(this.env.CONTAINER_INSTANCE_TYPE),
				// Required so Litestream can sync with R2 and PyJWKClient can fetch Access JWKS.
				enableInternet: true,
				env: buildContainerEnv(this.env),
			});
		}

		this.observeExit();
		const timeoutMs = parseInactivityTimeout(this.env.CONTAINER_INACTIVITY_TIMEOUT_MS);
		await container.setInactivityTimeout(timeoutMs);

		const port = container.getTcpPort(CONTAINER_PORT);
		for (let attempt = 0; attempt < HEALTH_CHECK_MAX_ATTEMPTS; attempt++) {
			try {
				const response = await port.fetch("http://container/api/health", {
					signal: AbortSignal.timeout(1000),
				});
				await response.body?.cancel();
				if (response.ok) {
					return;
				}
			} catch {
				// Container is still restoring SQLite via Litestream or booting Gunicorn.
			}
			await scheduler.wait(HEALTH_CHECK_INTERVAL_MS);
		}

		throw new Error(`Backend container did not become ready on port ${CONTAINER_PORT}`);
	}

	private observeExit(): void {
		if (this.monitoring) {
			return;
		}
		this.monitoring = this.ctx
			.container!.monitor()
			.then(() => console.log("Backend container exited cleanly"))
			.catch((error: unknown) => console.error("Backend container exited with error:", error))
			.finally(() => {
				this.monitoring = undefined;
			});
		this.ctx.waitUntil(this.monitoring);
	}
}

export default {
	async fetch(request: Request, env: Env): Promise<Response> {
		const stub = env.BACKEND_CONTAINER.getByName(SINGLETON_NAME);
		return stub.fetch(request);
	},
};
