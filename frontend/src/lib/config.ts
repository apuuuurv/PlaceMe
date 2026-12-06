/** Client-side feature flags (non-secret, embedded at build time). */

/**
 * Student self-registration UI. The backend flag ALLOW_PUBLIC_REGISTRATION is
 * authoritative; this only controls whether the UI offers the path. Default: off.
 */
export const SELF_REGISTRATION_ENABLED =
  import.meta.env.VITE_ENABLE_SELF_REGISTRATION === "true";
