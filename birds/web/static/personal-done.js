// No tokens or provider responses are sent to the opener.
history.replaceState(null, "", "/");
const { source, status } = document.body.dataset;
const message = { type: "bird:personal", source, status };
try {
  window.opener?.postMessage(message, location.origin);
} catch { /* Provider may isolate the browsing context. */ }
try {
  const channel = new BroadcastChannel("bird.personal.oauth");
  channel.postMessage(message);
  channel.close();
} catch { /* A manual check remains available in the original tab. */ }
if (status === "connected") window.close();
