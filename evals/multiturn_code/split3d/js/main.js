const App = globalThis.App; const s = App.Game.create(); App.Render.init(s); let last = performance.now();
function loop(t) { App.Game.step(s, (t - last) / 1000, App.keys); last = t; App.Render.draw(s); requestAnimationFrame(loop); }
requestAnimationFrame(loop);
