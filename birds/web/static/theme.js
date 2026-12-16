// Applied before first paint (classic script, loaded from 'self') so a saved theme never flashes.
(function () {
  try {
    var prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}") || {};
    if (prefs.theme === "light" || prefs.theme === "dark") document.documentElement.dataset.theme = prefs.theme;
    if (prefs.lang === "en" || prefs.lang === "fr") document.documentElement.lang = prefs.lang;
    if (localStorage.getItem("bird.side") === "0") document.documentElement.dataset.side = "closed";
    if (document.documentElement.hasAttribute("data-account-history")) {
      document.documentElement.dataset.first = "";
      if (history.state?.birdRead && !location.search && !location.hash &&
          performance.getEntriesByType("navigation")[0]?.type === "reload")
        document.documentElement.dataset.restoring = "";
      return;
    }
    // a stored conversation opens: the empty chat's hero stays hidden until its turns are drawn (app.js init)
    var current = localStorage.getItem("bird.current");
    var all = JSON.parse(localStorage.getItem("bird.convs") || "[]");
    // a first visit (no conversation kept): the sidebar's search and « Nouvelle conversation » are not drawn at all,
    // rather than drawn then taken away when app.js arrives (audit 4: the list jumped 86 px up, CLS 0.09)
    if (!all || !all.length) document.documentElement.dataset.first = "";
    var convs = current && all;
    for (var i = 0; convs && i < convs.length; i++)
      if (convs[i] && convs[i].id === current && convs[i].n > 0) document.documentElement.dataset.restoring = "";
  } catch (e) {
    /* storage unavailable: follow the system theme */
  }
})();
// A message sent before the chat's script has loaded (Enter or Ctrl+Enter typed in the first second of a slow
// page) is remembered here, and sent by app.js once it is ready, instead of being dropped without a word.
(function () {
  var root = document.documentElement;
  var ready = function () {
    return !!document.body && document.body.classList.contains("ready");
  };
  document.addEventListener(
    "keydown",
    function (e) {
      if (ready() || !e.target || e.target.id !== "composer-input") return;
      if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
      root.dataset.earlySend = e.ctrlKey || e.metaKey ? "mod" : "key";
      if (e.ctrlKey || e.metaKey) e.preventDefault();
    },
    true,
  );
  document.addEventListener(
    "input",
    function (e) {
      // the person went on writing: that Enter was a line of the message, not its end
      if (ready() || !e.target || e.target.id !== "composer-input" || e.inputType === "insertLineBreak") return;
      delete root.dataset.earlySend;
    },
    true,
  );
})();
