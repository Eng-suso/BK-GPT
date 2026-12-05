import { marked } from "marked";

/**
 * Chat markdown → HTML. The result is injected with `dangerouslySetInnerHTML`,
 * so `marked` must not emit attacker-controlled markup: raw HTML tokens and
 * images are dropped, and links are limited to safe protocols and forced to
 * `rel="noopener"`. Markdown proper (headings, lists, tables, code, emphasis)
 * is untouched.
 */
const SAFE_PROTOCOL = /^(https?:\/\/|mailto:|tel:)/i;

/**
 * The href to emit, or `null` to drop the link. Browsers strip tabs, newlines
 * and leading control characters before reading a URL, so the check runs on
 * the same string they will read. A path must stay on this site: `//host`,
 * `/\host` and their whitespace-padded variants resolve elsewhere.
 */
function safeHref(raw: string): string | null {
  // eslint-disable-next-line no-control-regex
  const href = raw.replace(/[\t\n\r]/g, "").replace(/^[\u0000-\u0020]+/, "");
  if (SAFE_PROTOCOL.test(href) || href.startsWith("#")) return href;
  if (!href.startsWith("/")) return null;
  const here = globalThis.location?.origin ?? "http://localhost";
  try {
    return new URL(href, here).origin === here ? href : null;
  } catch {
    return null;
  }
}

function escapeAttr(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

marked.use({
  gfm: true,
  breaks: true,
  renderer: {
    html: () => "",
    image: () => "",
    link(token) {
      const text = this.parser.parseInline(token.tokens);
      const href = safeHref(token.href || "");
      if (href === null) return text;
      const title = token.title ? ` title="${escapeAttr(token.title)}"` : "";
      return `<a href="${escapeAttr(href)}"${title} target="_blank" rel="noopener noreferrer nofollow">${text}</a>`;
    },
  },
});

export function renderMarkdown(source: string | undefined | null): string {
  return marked.parse(source ?? "", { async: false });
}
