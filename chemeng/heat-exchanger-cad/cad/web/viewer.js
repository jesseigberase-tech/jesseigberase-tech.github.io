// Interactive 3D viewer for the shell-and-tube heat exchanger model (glTF from build_model.py).
// Bundled with esbuild into hx-viewer.js (three.js + GLTFLoader + OrbitControls).
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

// parts that the cutaway slices in half (everything that hides the bundle)
const CUT = new Set(['shell', 'bonnet_front', 'bonnet_rear', 'gasket_front', 'gasket_rear',
  'noz_shell_in', 'noz_shell_out', 'noz_tube_in', 'noz_tube_out', 'stud']);
// parts shown in "bundle only" mode
const BUNDLE = new Set(['tube', 'baffle', 'tierod', 'ts_front', 'ts_rear']);

export async function createViewer(container, opts = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: !!opts.capture });
  renderer.setPixelRatio(opts.pixelRatio || Math.min(window.devicePixelRatio, 2));
  renderer.localClippingEnabled = true;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.75;
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(3, 6, 4);
  scene.add(sun, new THREE.HemisphereLight(0xffffff, 0x445566, 0.5));

  const camera = new THREE.PerspectiveCamera(28, 1, 0.05, 100);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;

  const loader = new GLTFLoader();
  const gltf = opts.buffer ? await loader.parseAsync(opts.buffer, '') : await loader.loadAsync(opts.url || 'model/heat_exchanger.glb');
  const model = gltf.scene;
  scene.add(model);

  // per-part materials so the cutaway plane only applies to the casing
  const clip = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0);
  const byPart = {};
  model.traverse((o) => {
    if (!o.isMesh) return;
    const key = (o.userData.part) || (o.parent && o.parent.userData.part) || o.name.split('#')[0];
    o.userData.partKey = key;
    o.userData.label = (o.userData.label) || (o.parent && o.parent.userData.label) || key;
    const cacheKey = key;
    if (!byPart[cacheKey]) {
      const m = o.material.clone();
      m.side = THREE.DoubleSide;
      byPart[cacheKey] = m;
    }
    o.material = byPart[cacheKey];
  });
  // node extras land on the node; meshes may be the node itself
  model.traverse((o) => { if (o.userData && o.userData.part) o.traverse((c) => { c.userData.partKey = o.userData.part; c.userData.label = o.userData.label; }); });

  const box = new THREE.Box3().setFromObject(model);
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const radius = size.length() / 2;
  controls.target.copy(center);

  const views = {
    iso: new THREE.Vector3(-0.85, 0.55, 1.0),
    iso2: new THREE.Vector3(0.9, 0.5, 1.0),
    side: new THREE.Vector3(0, 0.0001, 1),
    end: new THREE.Vector3(-1, 0.0001, 0.0001),
    top: new THREE.Vector3(0, 1, 0.0001),
    rear: new THREE.Vector3(1, 0.35, -0.6),
  };
  function setView(name, zoom = 1, targetX = null) {
    const dir = (views[name] || views.iso).clone().normalize();
    const c = center.clone();
    if (targetX !== null) c.x = targetX;
    const dist = radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * 0.82 / zoom;
    controls.target.copy(c);
    camera.position.copy(c).addScaledVector(dir, dist);
    camera.lookAt(c);
    controls.update();
  }

  function setCutaway(on) {
    for (const [k, m] of Object.entries(byPart)) {
      m.clippingPlanes = on && CUT.has(k) ? [clip] : [];
      m.needsUpdate = true;
    }
  }
  function setMode(mode) { // 'all' | 'bundle'
    model.traverse((o) => { if (o.isMesh) o.visible = mode !== 'bundle' || BUNDLE.has(o.userData.partKey); });
  }

  function resize() {
    const w = container.clientWidth, h = container.clientHeight;
    renderer.setSize(w, h, false);
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(container);
  resize();
  setView('iso');

  // hover labels
  const ray = new THREE.Raycaster();
  const ptr = new THREE.Vector2();
  let onHover = opts.onHover || null;
  renderer.domElement.addEventListener('pointermove', (e) => {
    if (!onHover) return;
    const r = renderer.domElement.getBoundingClientRect();
    ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera);
    const hits = ray.intersectObject(model, true).filter((h) => {
      if (!h.object.visible) return false;
      const planes = h.object.material.clippingPlanes;
      return !(planes && planes.length && planes[0].distanceToPoint(h.point) < 0);
    });
    onHover(hits.length ? hits[0].object.userData.label : null, e);
  });

  let running = true;
  (function loop() {
    if (!running) return;
    controls.update();
    renderer.render(scene, camera);
    requestAnimationFrame(loop);
  })();

  return {
    setView, setCutaway, setMode, renderer,
    render: () => renderer.render(scene, camera),
    stop: () => { running = false; },
  };
}

window.HXViewer = { createViewer };
