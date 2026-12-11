const App = globalThis.App; App.keys = {};
addEventListener("keydown", (e) => { if (e.code === "ArrowUp" || e.code === "KeyW") App.keys.up = true; });
addEventListener("keyup", (e) => { if (e.code === "ArrowUp" || e.code === "KeyW") App.keys.up = false; });
