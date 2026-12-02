// Applied before first paint (classic script, loaded from 'self') so a saved theme never flashes.
(function () {
  try {
    var prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}") || {};
    if (prefs.theme === "light" || prefs.theme === "dark") document.documentElement.dataset.theme = prefs.theme;
    if (prefs.lang === "en" || prefs.lang === "fr") document.documentElement.lang = prefs.lang;
    if (localStorage.getItem("bird.side") === "0") document.documentElement.dataset.side = "closed";
    // a stored conversation opens: the empty chat's hero stays hidden until its turns are drawn (app.js init)
    var current = localStorage.getItem("bird.current");
    var convs = current && JSON.parse(localStorage.getItem("bird.convs") || "[]");
    for (var i = 0; convs && i < convs.length; i++)
      if (convs[i] && convs[i].id === current && convs[i].n > 0) document.documentElement.dataset.restoring = "";
  } catch (e) {
    /* storage unavailable: follow the system theme */
  }
})();
