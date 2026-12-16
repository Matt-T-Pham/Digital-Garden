declare global {
	namespace App {
		interface Platform {
			env?: {
				INTERNAL_API_URL?: string;
				PUBLIC_API_URL?: string;
			};
			cf?: Record<string, unknown>;
			ctx?: {
				waitUntil(promise: Promise<unknown>): void;
				passThroughOnException(): void;
			};
		}
	}
}

export {};
