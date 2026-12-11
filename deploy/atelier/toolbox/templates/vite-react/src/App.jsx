import { useState } from "react";

export default function App() {
  const [count, setCount] = useState(0);
  return (
    <main className="app">
      <h1>Projet Bird</h1>
      <p>Vite et React sont prêts : modifie <code>src/App.jsx</code>.</p>
      <button type="button" onClick={() => setCount((n) => n + 1)}>
        Compteur : {count}
      </button>
    </main>
  );
}
