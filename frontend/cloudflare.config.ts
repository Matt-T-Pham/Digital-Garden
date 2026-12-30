export default {
	worker: {
		name: 'digital-garden',
		compatibilityDate: '2026-12-01',
		compatibilityFlags: ['nodejs_compat'],
		env: {
			PUBLIC_API_URL: {
				type: 'text',
				value: 'http://localhost:8000/api'
			}
		}
	}
};
