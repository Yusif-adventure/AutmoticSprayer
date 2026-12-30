import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import {
  DEFAULT_MODEL_URL,
  SprayerController,
  fitCameraToBounds,
  loadSprayerModel,
} from './sprayer.js';
import { MistSystem } from './mist.js';
import { AgentCommunication, DEFAULT_WS_URL } from './communication.js';

// --- DOM references ---
const container = document.getElementById('canvas-container');
const overlay = document.getElementById('viewport-overlay');
const overlayCard = document.getElementById('overlay-card');
const overlayTitle = document.getElementById('overlay-title');
const overlayMessage = document.getElementById('overlay-message');
const modelStatusEl = document.getElementById('model-status');
const modelPartsCountEl = document.getElementById('model-parts-count');
const partsListEl = document.getElementById('parts-list');
const headAngleEl = document.getElementById('head-angle');
const sprayDurationEl = document.getElementById('spray-duration');
const sprayStatusPill = document.getElementById('spray-status-pill');
const sprayStatusText = document.getElementById('spray-status-text');
const btnStart = document.getElementById('btn-start');
const btnStop = document.getElementById('btn-stop');
const agentPill = document.getElementById('agent-connection-pill');
const agentStatusText = document.getElementById('agent-status-text');

// --- Scene setup ---
const scene = new THREE.Scene();

const camera = new THREE.PerspectiveCamera(
  45,
  container.clientWidth / Math.max(container.clientHeight, 1),
  0.01,
  1000
);
camera.position.set(2, 1.5, 2.5);

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(container.clientWidth, container.clientHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
container.appendChild(renderer.domElement);

// --- Controls ---
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.06;

// --- Lighting ---
const hemiLight = new THREE.HemisphereLight(0xf8fafc, 0x334155, 1.2);
scene.add(hemiLight);

const keyLight = new THREE.DirectionalLight(0xffffff, 2.0);
keyLight.position.set(5, 8, 6);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(2048, 2048);
scene.add(keyLight);

const rimLight = new THREE.DirectionalLight(0x38bdf8, 0.7);
rimLight.position.set(-5, 4, -5);
scene.add(rimLight);

// Reference helpers scaled after the model loads
let gridHelper = new THREE.GridHelper(4, 20, 0x475569, 0x1e293b);
scene.add(gridHelper);

// --- Subsystems ---
let sprayerController = null;
let isSpraying = false;
let sprayDurationSeconds = 0;

const mistSystem = new MistSystem(scene);
const wsUrl = new URLSearchParams(window.location.search).get('ws') || DEFAULT_WS_URL;

function buildStatusPayload() {
  return {
    type: 'status',
    spraying: isSpraying,
    durationSeconds: Number(sprayDurationSeconds.toFixed(2)),
    angleDegrees: sprayerController
      ? Number(sprayerController.getAngleDegrees().toFixed(2))
      : 0,
    modelLoaded: sprayerController !== null,
    timestamp: new Date().toISOString(),
  };
}

function handleAgentCommand(message) {
  const command = message.command.trim().toLowerCase();

  if (command === 'start_spray') {
    const ok = sprayerController !== null;
    if (ok) startSpraying();
    agentComm.send({ type: 'ack', command, ok, spraying: isSpraying });
    return;
  }

  if (command === 'stop_spray') {
    const ok = sprayerController !== null;
    if (ok) stopSpraying();
    agentComm.send({ type: 'ack', command, ok, spraying: isSpraying });
    return;
  }

  if (command === 'get_status') {
    agentComm.send(buildStatusPayload());
    return;
  }

  console.warn('[SmartSpray] Unknown agent command:', command);
  agentComm.send({
    type: 'ack',
    command,
    ok: false,
    error: 'unknown_command',
    spraying: isSpraying,
  });
}

const agentComm = new AgentCommunication({
  onStatusChange: (status) => {
    agentPill.dataset.state = status;
    agentStatusText.textContent = status.charAt(0).toUpperCase() + status.slice(1);
    if (status === 'connected') {
      agentComm.send(buildStatusPayload());
    }
  },
  onCommand: handleAgentCommand,
});
agentComm.connect(wsUrl);

// --- Spray state & controls ---
function formatDuration(totalSeconds) {
  const mins = Math.floor(totalSeconds / 60);
  const secs = Math.floor(totalSeconds % 60);
  const tenths = Math.floor((totalSeconds % 1) * 10);
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`;
}

function updateSprayUI() {
  sprayStatusPill.dataset.state = isSpraying ? 'spraying' : 'idle';
  sprayStatusText.textContent = isSpraying ? 'Spraying' : 'Idle';
  sprayDurationEl.textContent = formatDuration(sprayDurationSeconds);

  const modelReady = sprayerController !== null;
  btnStart.disabled = !modelReady || isSpraying;
  btnStop.disabled = !modelReady || !isSpraying;
}

function startSpraying() {
  if (!sprayerController || isSpraying) return;

  isSpraying = true;
  sprayDurationSeconds = 0;
  sprayerController.setSpraying(true);
  mistSystem.setActive(true);
  updateSprayUI();
  agentComm.send(buildStatusPayload());
}

function stopSpraying() {
  if (!sprayerController || !isSpraying) return;

  isSpraying = false;
  sprayerController.setSpraying(false);
  mistSystem.setActive(false);
  updateSprayUI();
  agentComm.send(buildStatusPayload());
}

btnStart.addEventListener('click', startSpraying);
btnStop.addEventListener('click', stopSpraying);

// --- Overlay helpers ---
function showLoading(title, message) {
  overlay.classList.remove('hidden');
  overlayCard.classList.remove('is-error');
  overlayTitle.textContent = title;
  overlayMessage.innerHTML = message;
}

function showError(title, message) {
  overlay.classList.remove('hidden');
  overlayCard.classList.add('is-error');
  overlayTitle.textContent = title;
  overlayMessage.innerHTML = message;
}

function hideOverlay() {
  overlay.classList.add('hidden');
}

function updatePartsUI(objects) {
  modelPartsCountEl.textContent = String(objects.length);
  partsListEl.innerHTML = '';

  if (objects.length === 0) {
    const li = document.createElement('li');
    li.className = 'muted';
    li.textContent = 'No named objects found in scene.';
    partsListEl.appendChild(li);
    return;
  }

  for (const obj of objects) {
    const li = document.createElement('li');
    const nameSpan = document.createElement('span');
    nameSpan.textContent = obj.name;

    const tag = document.createElement('span');
    const isPart2 = obj.name.toLowerCase().replace(/[\s_]+/g, ' ').trim() === 'part 2';
    tag.className = isPart2 ? 'part-tag' : 'part-tag static';
    tag.textContent = isPart2 ? 'Rotating head' : 'Stationary';

    li.appendChild(nameSpan);
    li.appendChild(tag);
    partsListEl.appendChild(li);
  }
}

function addReferenceGridForModel(bounds) {
  scene.remove(gridHelper);
  gridHelper.geometry.dispose();
  if (Array.isArray(gridHelper.material)) {
    gridHelper.material.forEach((m) => m.dispose());
  } else {
    gridHelper.material.dispose();
  }

  const maxDim = Math.max(bounds.size.x, bounds.size.y, bounds.size.z, 0.01);
  const gridSize = maxDim * 4;
  gridHelper = new THREE.GridHelper(gridSize, 20, 0x475569, 0x1e293b);
  gridHelper.position.set(bounds.center.x, bounds.box.min.y, bounds.center.z);
  scene.add(gridHelper);

  // Position key light relative to model scale
  keyLight.position.set(
    bounds.center.x + maxDim * 2.5,
    bounds.center.y + maxDim * 4,
    bounds.center.z + maxDim * 3
  );
  rimLight.position.set(
    bounds.center.x - maxDim * 2.5,
    bounds.center.y + maxDim * 2,
    bounds.center.z - maxDim * 2.5
  );
}

// --- Load GLB Model ---
async function init() {
  showLoading(
    'Loading 3D Model…',
    `Fetching <code>${DEFAULT_MODEL_URL}</code>`
  );
  modelStatusEl.textContent = 'Loading…';

  try {
    const modelData = await loadSprayerModel(DEFAULT_MODEL_URL, (event) => {
      if (event.total > 0) {
        const percent = Math.round((event.loaded / event.total) * 100);
        overlayMessage.innerHTML = `Loading <code>${DEFAULT_MODEL_URL}</code> (${percent}%)`;
      }
    });

    scene.add(modelData.root);
    addReferenceGridForModel(modelData.bounds);
    const { maxDim } = fitCameraToBounds(camera, controls, modelData.bounds);

    sprayerController = new SprayerController(modelData);
    mistSystem.setScale(maxDim);

    // Start idle until the user clicks Start Spraying (or agent commands it in Milestone 5)
    isSpraying = false;
    sprayDurationSeconds = 0;
    updateSprayUI();

    updatePartsUI(modelData.objects);
    modelStatusEl.textContent = 'Loaded';
    hideOverlay();
  } catch (error) {
    console.error('[SmartSpray] Failed to load GLB model:', error);
    modelStatusEl.textContent = 'Missing / Error';
    modelPartsCountEl.textContent = '0';
    partsListEl.innerHTML = '<li class="muted">Model not loaded.</li>';
    showError(
      'Unable to load model',
      `Place your exported model at <code>SmartSpray/simulator/public${DEFAULT_MODEL_URL}</code> and refresh this page.`
    );
  }
}

// --- Responsive resize ---
function handleResize() {
  const width = container.clientWidth;
  const height = Math.max(container.clientHeight, 1);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height);
}

window.addEventListener('resize', handleResize);

// --- Animation loop (delta time) ---
const clock = new THREE.Clock();
const nozzleWorldPos = new THREE.Vector3();
const nozzleWorldDir = new THREE.Vector3();

function animate() {
  requestAnimationFrame(animate);
  const deltaTime = Math.min(clock.getDelta(), 0.1);

  controls.update();

  let hasNozzle = false;
  if (sprayerController) {
    sprayerController.update(deltaTime);
    headAngleEl.textContent = `${sprayerController.getAngleDegrees().toFixed(1)}°`;
    hasNozzle = sprayerController.getNozzleWorldTransform(nozzleWorldPos, nozzleWorldDir);
  }

  if (isSpraying) {
    sprayDurationSeconds += deltaTime;
    sprayDurationEl.textContent = formatDuration(sprayDurationSeconds);
  }

  if (hasNozzle) {
    mistSystem.update(deltaTime, nozzleWorldPos, nozzleWorldDir);
  } else {
    mistSystem.update(deltaTime);
  }

  renderer.render(scene, camera);
}

init();
animate();
