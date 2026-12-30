export interface MaskedTokenSource {
  masked_api_key?: string | null;
  api_key?: string | null;
  api_token?: string | null;
  config_json?: {
    api_token?: string | null;
    api_key?: string | null;
    [key: string]: unknown;
  } | null;
  [key: string]: unknown;
}

const DEFAULT_MASKED_TOKEN = '••••••••••••';

/**
 * Masks a raw API token string, keeping only a short trailing suffix when safe.
 */
export function maskTokenString(rawToken: string): string {
  const token = rawToken.trim();
  if (!token) {
    return DEFAULT_MASKED_TOKEN;
  }
  if (token.length <= 4) {
    return '••••';
  }
  if (token.length <= 8) {
    return `${'•'.repeat(token.length - 2)}${token.slice(-2)}`;
  }
  const maskedLength = Math.min(token.length - 4, 12);
  return `${'•'.repeat(maskedLength)}${token.slice(-4)}`;
}

/**
 * Resolves a masked API token display string for an existing source or integration.
 * Falls back to a fixed bullet mask when the backend omits write-only credentials.
 */
export function getMaskedApiToken(source?: MaskedTokenSource | null): string {
  if (!source) {
    return DEFAULT_MASKED_TOKEN;
  }
  if (typeof source.masked_api_key === 'string' && source.masked_api_key.trim()) {
    return source.masked_api_key;
  }
  const rawToken =
    source.api_key ||
    source.api_token ||
    source.config_json?.api_token ||
    source.config_json?.api_key;

  if (typeof rawToken === 'string' && rawToken.trim()) {
    return maskTokenString(rawToken);
  }
  return DEFAULT_MASKED_TOKEN;
}
