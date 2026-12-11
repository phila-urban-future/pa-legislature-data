import type { APIRoute } from "astro";
import { posts, weekday } from "../../lib/blog";

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
export const GET: APIRoute = ({ site }) => {
  const base = import.meta.env.BASE_URL.replace(/\/$/, "");
  const root = new URL(`${base}/`, site ?? "http://localhost/").href;
  const items = posts().filter((p) => p.approved).slice(0, 30).map((p) => {
    const url = `${root}blog/${p.date}/`;
    const text = p.note ?? `${p.memos.length} new co-sponsorship memos circulated in the Pennsylvania General Assembly.`;
    return `<item><title>${esc(`${weekday(p.date)}: ${p.memos.length} new memos`)}</title><link>${url}</link><guid>${url}</guid><pubDate>${new Date(p.date + "T13:00:00Z").toUTCString()}</pubDate><description>${esc(text)}</description></item>`;
  }).join("");
  const xml = `<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Pennsylvania General Assembly record: daily memos</title><link>${root}blog/</link><description>A daily look at the newest co-sponsorship memos, from the Center for Philadelphia's Urban Future.</description>${items}</channel></rss>`;
  return new Response(xml, { headers: { "Content-Type": "application/rss+xml; charset=utf-8" } });
};
