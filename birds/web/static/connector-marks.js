// Match reviewed endpoints, never names, suggested image links or domain suffixes.
// Chat lists expose only the server-generated id (see chat_connectors.connector_id) and host.
const services = [
  ["https://mcp.notion.com/mcp", "c-1cbd18bf1818c780", "notion"],
  ["https://mcp.data.gouv.fr/mcp", "c-26ee57a44c00e9d0", "data-gouv"],
  ["https://api.githubcopilot.com/mcp/", "c-ca602dd499edea08", "github"],
  ["https://mcp.canva.com/mcp", "c-24827faf23964bbb", "canva"],
  ["https://mcp.atlassian.com/v1/mcp/authv2", "c-704a04845e8f89b9", "atlassian"],
  ["https://mcp.airtable.com/mcp", "c-7531d18c3b1b13ff", "airtable"],
  ["https://mcp.linear.app/mcp", "c-fb39103c7d2edac2", "linear"],
  ["https://learn.microsoft.com/api/mcp", "c-b4114941dc55dc3c", "microsoft-learn"],
  ["https://mcp.exa.ai/mcp", "c-fbe825d2014575c8", "exa"],
  ["https://mcp.miro.com/mcp", "c-f9f51a664738a73f", "miro"],
  ["https://mcp.monday.com/mcp", "c-f4a4018a97bc2afe", "monday"],
  ["https://mcp.clickup.com/mcp", "c-5a383e71c3985e03", "clickup"],
  ["https://mcp.railway.com/mcp", "c-70ffc02e27c94a2d", "railway"],
  ["https://mcp.supabase.com/mcp", "c-17fb03d8b3d8a7db", "supabase"],
  ["https://mcp.vercel.com", "c-37a30e4bfcf9dbab", "vercel"],
  ["https://gitlab.com/api/v4/mcp", "c-01a353652b2cd40e", "gitlab"],
  ["https://mcp.context7.com/mcp", "c-2be54a7cb07fead4", "context7"],
  ["https://huggingface.co/mcp", "c-eb83cb858c6b1ba6", "huggingface"],
  ["https://mcp.deepwiki.com/mcp", "c-ac8625207ef936e9", "deepwiki"],
  ["https://docs.mcp.cloudflare.com/mcp", "c-c33b751bf4d7e474", "cloudflare-docs"],
  ["https://mcp.sentry.dev/mcp", "c-956f74053c03bea0", "sentry"],
  ["https://mcp.stripe.com", "c-bcef8851a44049aa", "stripe"],
  ["https://developers.openai.com/mcp", "c-279c2206d903acc3", "openai-docs"],
  ["https://docs.langchain.com/mcp", "c-c5255785ca806e81", "langchain-docs"],
  ["https://docs.firecrawl.dev/mcp", "c-adc3592c2fa0ff6c", "firecrawl-docs"],
  ["https://docs.perplexity.ai/mcp", "c-6b6b75059257bdc4", "perplexity-docs"],
  ["https://mcp.neon.tech/mcp", "c-7a44e11d8de66005", "neon"],
  ["https://mcp.netlify.com/mcp", "c-1a1d03034f6ade51", "netlify"],
  ["https://mcp.webflow.com/mcp", "c-75690c07e6062087", "webflow"],
  ["https://mcp.mermaidchart.com/mcp", "c-95b5c460a6212613", "mermaid-chart"],
  ["https://mcp.intercom.com/mcp", "c-346e2329cfd4ff4f", "intercom"],
  ["https://mcp.posthog.com/mcp", "c-e755da2a2c46d3a9", "posthog"],
  ["https://mcp.amplitude.com/mcp", "c-4eeee68bab433e9a", "amplitude"],
  ["https://mcp.postman.com/mcp", "c-a8ee2a3a73bdd8fd", "postman"],
  ["https://mcp.paypal.com/mcp", "c-fc49e74370e4f3c6", "paypal"],
  ["https://mcp.tavily.com/mcp/", "c-719abfe612a87d71", "tavily"],
].map(([url, id, key]) => ({ url, id, key, host: new URL(url).hostname }));

export function markKey(c) {
  return services.find((s) => c.url
    ? s.url === c.url && (!c.host || c.host === s.host)
    : s.id === c.id && s.host === c.host)?.key;
}

export function connectorMark(c, cls = "cn-mono") {
  const key = markKey(c);
  const fallback = () => {
    const span = document.createElement("span");
    span.setAttribute("aria-hidden", "true");
    span.className = cls + (key === "data-gouv" ? " is-data-gouv" : "");
    span.textContent = key === "data-gouv" ? "FR" : c.monogram || (c.label || "M")[0].toUpperCase();
    return span;
  };
  if (!key || key === "data-gouv") return fallback();
  const img = document.createElement("img");
  img.alt = "";
  img.draggable = false;
  img.className = cls;
  img.addEventListener("error", () => img.replaceWith(fallback()), { once: true });
  img.src = new URL(`./connector-marks.svg#${key}`, import.meta.url).href;
  return img;
}
