const App = (globalThis.App = globalThis.App || {});
App.Game = { create() { return { car: { x: 0, z: 0 }, enemies: [{ x: 10, z: 10 }, { x: 13, z: 10 }], shots: [], score: 0 }; },
  step(s, dt, keys) { if (keys.up) s.car.z -= 5 * dt; for (const e of s.enemies) { const dx = s.car.x - e.x, dz = s.car.z - e.z, d = Math.hypot(dx, dz); if (d > 1) { e.x += dx / d * 2 * dt; e.z += dz / d * 2 * dt; } } return s; } };
if (typeof module !== "undefined") module.exports = App.Game;
