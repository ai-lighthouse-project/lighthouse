// Which links clicked in an actor's pane the page opens itself, worked out apart from the page (pure; Vitest:
// link-rules.test.ts). (29.6: whatever key is held -- no rule for the click itself.)

/** A link to a web page outside this platform (`href` read from the page at `base`): its whole address; "" for any other
 * (a link to this platform, mailto:, file:, one that is no address). */
export function webLink(href: string, base: string): string {
  try {
    const u = new URL(href, base);
    return /^https?:$/.test(u.protocol) && u.origin !== new URL(base).origin ? u.href : "";
  } catch {
    return "";
  }
}

/** (29.6) Whether `url` asks for Google's OAuth consent -- an app's sign-in to Google: Mail's, Calendar's -- the system's
 * browser's to open, never Lighthouse's Browser's: a page of accounts.google.com at /o/oauth2/... (the consent request),
 * /signin/oauth... (its consent pages), or a sign-in page there for an OAuth client (/signin/..., /v3/signin/... with a
 * client_id). Google sends the answer to a listener on 127.0.0.1 that the app's backend runs, so the page must be on
 * that machine; in the system's browser the user's Google session is there already (an account picked, Allow); and
 * Google refuses OAuth in a browser an app embeds, as Lighthouse's is. */
export function googleConsent(url: string): boolean {
  try {
    const u = new URL(url);
    if (u.protocol !== "https:" || u.hostname.toLowerCase() !== "accounts.google.com") return false;
    const at = u.pathname;
    if (/^\/o\/oauth2(\/|$)/.test(at) || /^\/signin\/oauth(\/|$)/.test(at)) return true;
    return /^\/(v3\/)?signin(\/|$)/.test(at) && u.searchParams.has("client_id");
  } catch {
    return false;
  }
}
