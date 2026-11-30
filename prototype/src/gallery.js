// Character lineup: every record ID dressed in the anime style, animated, with its ID shown (CLAUDE.md §4 debug rule).
// TEMPORARY stand-ins on the shared Mixamo rig. Only the creator approves looks.
import * as THREE from 'three';
import { dressAnime, tickExtras } from './anime.js';
import { LOOKS, GALLERY_ORDER } from './looks.js';

export function createGallery(gltf, cloneFn, labelsEl) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0b0a10);
  scene.fog = new THREE.Fog(0x0b0a10, 9, 22);
  const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 100);
  scene.add(new THREE.HemisphereLight(0xcfd6ff, 0x221a26, 1.1));
  const key = new THREE.DirectionalLight(0xfff1e0, 2.6); key.position.set(3, 6, 6); key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024); Object.assign(key.shadow.camera, { left: -7, right: 7, top: 5, bottom: -1 }); scene.add(key);
  const rim = new THREE.DirectionalLight(0x9a7bff, 2.0); rim.position.set(-4, 3, -5); scene.add(rim);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(9, 64), new THREE.MeshStandardMaterial({ color: 0x15141b, roughness: 0.85 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);

  const strip = (c) => { c = c.clone(); c.tracks = c.tracks.filter((t) => !t.name.endsWith('.scale')); return c; };
  const idle = strip(THREE.AnimationClip.findByName(gltf.animations, 'idle'));
  const chars = [];
  const n = GALLERY_ORDER.length;
  GALLERY_ORDER.forEach((id, i) => {
    const look = LOOKS[id];
    const root = cloneFn(gltf.scene);
    const { bones, extras } = dressAnime(root, look);
    const mixer = new THREE.AnimationMixer(root);
    const a = mixer.clipAction(idle); a.play(); a.time = i * 0.7; // de-sync the idles
    mixer.update(0); root.updateMatrixWorld(true);
    const top = new THREE.Vector3(); bones.HeadTop_End.getWorldPosition(top);
    root.scale.setScalar(look.height / top.y);
    const x = (i - (n - 1) / 2) * 1.35, z = -Math.abs(i - (n - 1) / 2) * 0.35;
    root.position.set(x, 0, z); root.rotation.y = -x * 0.08;
    scene.add(root);
    const label = document.createElement('div'); label.className = 'glabel';
    label.innerHTML = `<b>${look.name}</b><span>${id} · ${look.side} · ${look.height.toFixed(2)} m</span>`;
    labelsEl.appendChild(label);
    chars.push({ id, look, root, mixer, extras, label, x, z });
  });

  let focus = -1, yaw = 0, t = 0;
  const cam = { pos: new THREE.Vector3(0, 1.5, 8.5), look: new THREE.Vector3(0, 1.0, 0) };
  const api = {
    scene, camera, chars,
    get focus() { return focus; },
    setFocus(i) { focus = i; const c = chars[i]; $note(c ? c.look.note : 'All characters. Tap a name, or use ◀ ▶. Drag to turn them.'); },
    next(d) { api.setFocus(focus + d < -1 ? n - 1 : focus + d >= n ? -1 : focus + d); },
    drag(dx) { yaw += dx * 0.01; },
    update(dt, w, h) {
      t += dt;
      camera.aspect = w / h; camera.updateProjectionMatrix();
      const narrow = w / h < 1;
      for (const c of chars) { c.mixer.update(dt); tickExtras(c.extras, dt); c.root.rotation.y = -c.x * 0.08 + yaw; }
      let wantPos, wantLook;
      if (focus < 0) { wantPos = new THREE.Vector3(0, 1.55, narrow ? 13.5 : 8.2); wantLook = new THREE.Vector3(0, 1.0, 0); }
      else { const c = chars[focus], hgt = c.look.height; wantPos = new THREE.Vector3(c.x, hgt * 0.72, c.z + (narrow ? 3.4 : 2.6)); wantLook = new THREE.Vector3(c.x, hgt * 0.62, c.z); }
      const k = Math.min(1, dt * 3); cam.pos.lerp(wantPos, k); cam.look.lerp(wantLook, k);
      camera.position.copy(cam.pos); camera.lookAt(cam.look);
      // labels follow heads
      const v = new THREE.Vector3();
      chars.forEach((c, i) => {
        v.set(c.x, c.look.height + 0.28 + (focus < 0 && i % 2 ? 0.32 : 0), c.z).project(camera);
        const show = v.z < 1 && (focus < 0 || focus === i);
        c.label.style.display = show ? '' : 'none';
        c.label.style.transform = `translate(-50%,-100%) translate(${(v.x * 0.5 + 0.5) * w}px,${(-v.y * 0.5 + 0.5) * h}px)`;
        c.label.classList.toggle('small', focus < 0);
      });
    },
  };
  let $note = () => {};
  api.onNote = (fn) => { $note = fn; };
  chars.forEach((c, i) => c.label.addEventListener('click', () => api.setFocus(i)));
  return api;
}
