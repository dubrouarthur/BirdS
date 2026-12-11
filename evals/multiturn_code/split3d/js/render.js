import * as THREE from "three";
const App = globalThis.App;
App.Render = { init(s) { const scene = new THREE.Scene(); const cam = new THREE.PerspectiveCamera(60, 2, 0.1, 500); const r = new THREE.WebGLRenderer();
  r.setSize(640, 360); document.getElementById("view").appendChild(r.domElement); scene.add(new THREE.AmbientLight(0xffffff, 1));
  const car = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 2), new THREE.MeshStandardMaterial({ color: 0xff0000 })); car.name = "car"; scene.add(car);
  const en = s.enemies.map(() => { const m = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ color: 0x00ff00 })); scene.add(m); return m; });
  this.v = { scene, cam, r, car, en }; },
  draw(s) { const v = this.v; v.car.position.set(s.car.x, 0, s.car.z); s.enemies.forEach((e, i) => v.en[i].position.set(e.x, 0, e.z));
    v.cam.position.set(s.car.x, 5, s.car.z + 8); v.cam.lookAt(v.car.position); v.r.render(v.scene, v.cam); } };
