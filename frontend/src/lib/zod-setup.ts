import { z } from "zod";

// The page ships a Content-Security-Policy without 'unsafe-eval' (frontend/nginx/default.conf).
// zod decides once, when a schema is built, whether it may compile a validator with eval: the
// probe is caught and the fallback is zod's own interpreted path, so nothing breaks, but the
// browser logs the refusal as a policy violation on every screen. Told here, before any schema
// module is loaded, zod skips the probe and the console stays clean (audit, 9 Dec).
z.config({ jitless: true });
