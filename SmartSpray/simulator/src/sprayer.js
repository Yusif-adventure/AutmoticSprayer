import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

export const DEFAULT_MODEL_URL = '/models/Atomated_Sprayer_Assembly.glb';

/**
 * Loads the exported Automated_Sprayer.glb assembly without modifying its geometry
 * or internal assembly positioning, inspects its scene objects, and computes
 * bounding information so the camera can frame it properly.
 *
 * Milestone 1 focuses on loading and inspecting the actual model.
 * Milestone 2 will use the inspected geometry of `Part 2` to determine its exact
 * rotation axis and pivot for the 60-degree horizontal oscillation.
 */
export function loadSprayerModel(url = DEFAULT_MODEL_URL, onProgress) {
  const loader = new GLTFLoader();

  return new Promise((resolve, reject) => {
    loader.load(
      url,
      (gltf) => {
        const root = gltf.scene;
        root.name = 'Automated_Sprayer_Root';

        // Onshape exports GLB assemblies Z-up; rotate the wrapper root so the
        // assembly stands upright in Three.js Y-up space without modifying the
        // GLB file or internal part positions.
        root.rotation.x = -Math.PI / 2;

        // Enable shadows cleanly on all meshes while preserving original materials
        root.traverse((obj) => {
          if (obj.isMesh) {
            obj.castShadow = true;
            obj.receiveShadow = true;
          }
        });

        // Compute world bounding box of the complete assembly
        root.updateMatrixWorld(true);
        const assemblyBox = new THREE.Box3().setFromObject(root);
        const assemblySize = new THREE.Vector3();
        const assemblyCenter = new THREE.Vector3();
        assemblyBox.getSize(assemblySize);
        assemblyBox.getCenter(assemblyCenter);

        // Inspect top-level scene objects and named components
        const objects = inspectSceneObjects(root);
        const sprayHead = findNamedObject(root, 'Part 2');
        const sprayHeadNode = findNamedObject(root, 'occurrence of Part 2') || sprayHead;
        const pivotRef = findNamedObject(root, 'Part 3');

        // Compute the rotation pivot from the actual GLB geometry (Part 3's shaft center)
        const pivotWorld = computePivotWorldPosition(root, pivotRef, sprayHeadNode);

        console.group('[SmartSpray] GLB Model Inspection');
        console.log('Assembly size:', formatVec3(assemblySize));
        console.log('Assembly center:', formatVec3(assemblyCenter));
        console.log('Assembly min:', formatVec3(assemblyBox.min));
        console.log('Assembly max:', formatVec3(assemblyBox.max));
        console.table(
          objects.map((o) => ({
            name: o.name,
            type: o.type,
            meshes: o.meshCount,
            size: `${o.size.x.toFixed(4)} × ${o.size.y.toFixed(4)} × ${o.size.z.toFixed(4)}`,
            center: `${o.center.x.toFixed(4)}, ${o.center.y.toFixed(4)}, ${o.center.z.toFixed(4)}`,
          }))
        );
        if (sprayHead) {
          console.log('Identified rotating head ("Part 2"):', sprayHead);
          console.log('Oscillation target node:', sprayHeadNode.name);
        } else {
          console.warn('Could not find an object named "Part 2" in the GLB scene.');
        }
        if (pivotRef) {
          console.log('Pivot axis derived from "Part 3" center (world):', formatVec3(pivotWorld));
        } else {
          console.warn('"Part 3" not found; falling back to Part 2 center for pivot.');
        }
        console.groupEnd();

        resolve({
          gltf,
          root,
          objects,
          sprayHead,
          sprayHeadNode,
          pivotRef,
          pivotWorld,
          bounds: {
            box: assemblyBox,
            size: assemblySize,
            center: assemblyCenter,
          },
        });
      },
      onProgress,
      (error) => {
        reject(error);
      }
    );
  });
}

/**
 * Fits a PerspectiveCamera and OrbitControls smoothly to the loaded assembly bounds.
 */
export function fitCameraToBounds(camera, controls, bounds, padding = 1.6) {
  const { size, center } = bounds;
  const maxDim = Math.max(size.x, size.y, size.z, 0.001);
  const fovRad = THREE.MathUtils.degToRad(camera.fov);
  const distance = (maxDim / (2 * Math.tan(fovRad / 2))) * padding;

  // Position camera at a natural isometric front-right angle
  const direction = new THREE.Vector3(1.1, 0.65, 1.35).normalize();
  camera.position.copy(center).addScaledVector(direction, distance);

  // Adapt near/far planes to the model scale so tiny or large CAD exports render cleanly
  camera.near = Math.max(maxDim / 1000, 0.0001);
  camera.far = Math.max(maxDim * 100, 100);
  camera.updateProjectionMatrix();

  controls.target.copy(center);
  controls.minDistance = maxDim * 0.25;
  controls.maxDistance = maxDim * 12;
  controls.update();

  return { maxDim, distance };
}

/**
 * Collects metadata for direct children (or top-level named nodes) of the GLB scene.
 */
function normalizeNodeName(name) {
  return (name || '').toLowerCase().replace(/[\s_]+/g, ' ').trim();
}

function inspectSceneObjects(root) {
  const results = [];

  // Collect actual named part nodes that hold geometry (handles both flat Part
  // exports and nested Onshape Assembly exports like Assembly 1 -> occurrence -> Part).
  root.traverse((node) => {
    if (!node.isMesh && !node.isGroup) return;
    if (node === root) return;
    const normName = normalizeNodeName(node.name);
    if (normName.startsWith('occurrence of ')) return;
    if (normName === 'assembly 1') return;

    const hasDirectMesh = node.isMesh || node.children.some((c) => c.isMesh);
    if (!hasDirectMesh) return;

    // Avoid listing individual primitive sub-meshes when their parent is already the named Part
    const parentNorm = node.parent ? normalizeNodeName(node.parent.name) : '';
    if (
      node.parent &&
      node.parent.isGroup &&
      node.parent !== root &&
      !parentNorm.startsWith('occurrence of ') &&
      parentNorm !== 'assembly 1'
    ) {
      return;
    }

    const box = new THREE.Box3().setFromObject(node);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();

    if (!box.isEmpty()) {
      box.getSize(size);
      box.getCenter(center);
    }

    let meshCount = 0;
    node.traverse((n) => {
      if (n.isMesh) meshCount += 1;
    });

    results.push({
      name: node.name || '(unnamed)',
      type: node.type,
      meshCount,
      size,
      center,
      origin: node.position.clone(),
      object: node,
    });
  });

  return results;
}

function findNamedObject(root, targetName) {
  const normalizedTarget = normalizeNodeName(targetName);
  let match = null;

  root.traverse((obj) => {
    if (!match && obj.name && normalizeNodeName(obj.name) === normalizedTarget) {
      match = obj;
    }
  });

  return match;
}

/**
 * Computes the world-space rotation pivot from the actual GLB geometry.
 * Uses the bounding-box center of `Part 3` (the stationary shaft inside Part 2)
 * when available, falling back to Part 2's bounding-box center.
 */
function computePivotWorldPosition(root, pivotRef, fallbackNode) {
  root.updateMatrixWorld(true);
  const target = pivotRef || fallbackNode;
  const center = new THREE.Vector3();

  if (target) {
    const box = new THREE.Box3().setFromObject(target);
    if (!box.isEmpty()) {
      box.getCenter(center);
    }
  }

  return center;
}

function formatVec3(v) {
  return `(${v.x.toFixed(4)}, ${v.y.toFixed(4)}, ${v.z.toFixed(4)})`;
}

/**
 * Controls horizontal oscillation of `Part 2` around the geometry-derived pivot
 * while keeping `spray`, `Part 1`, and `Part 3` stationary.
 *
 * Sweep: -30° to +30° (60° total) centered on the initial assembly orientation.
 * Motion: smooth, continuous sinusoidal sweep using delta time.
 */
export class SprayerController {
  constructor(modelData, { sweepDegrees = 60, cycleSeconds = 4.0 } = {}) {
    this.modelData = modelData;
    this.amplitudeRad = THREE.MathUtils.degToRad(sweepDegrees / 2);
    this.angularSpeed = (Math.PI * 2) / cycleSeconds;

    this.isSpraying = false;
    this.phase = 0;
    this.currentAngleRad = 0;
    this.pivotGroup = null;
    this.nozzleTip = null;
    this.nozzleDirAnchor = null;

    this._setupPivot();
    this._setupNozzleAnchor();
  }

  _setupPivot() {
    const { root, sprayHeadNode, pivotWorld } = this.modelData;
    if (!sprayHeadNode || !root) {
      console.warn('[SmartSpray] Cannot set up oscillation pivot: Part 2 not found.');
      return;
    }

    root.updateMatrixWorld(true);

    // Place pivot group inside `root` (Onshape Z-up frame), so rotating around
    // its local +Z axis produces an exact horizontal sweep in Three.js Y-up space.
    const pivotGroup = new THREE.Group();
    pivotGroup.name = 'Part2_Oscillation_Pivot';
    pivotGroup.position.copy(root.worldToLocal(pivotWorld.clone()));

    root.add(pivotGroup);
    pivotGroup.updateMatrixWorld(true);

    // Reparent Part 2 while preserving its exact initial world transform.
    pivotGroup.attach(sprayHeadNode);

    this.pivotGroup = pivotGroup;
  }

  /**
   * Computes the nozzle tip position and outward spray direction directly from
   * `Part 2`'s geometry relative to the `Part 3` pivot axis, and attaches anchor
   * nodes to `Part 2` so the mist follows its oscillation automatically.
   */
  _setupNozzleAnchor() {
    const { sprayHead, pivotWorld } = this.modelData;
    if (!sprayHead || !this.pivotGroup) return;

    sprayHead.updateMatrixWorld(true);

    // Compute Part 2's bounding box in its own local space (independent of current rotation)
    const invHeadMatrix = sprayHead.matrixWorld.clone().invert();
    const localBox = new THREE.Box3();
    const corner = new THREE.Vector3();

    sprayHead.traverse((node) => {
      if (!node.isMesh || !node.geometry) return;
      node.geometry.computeBoundingBox();
      if (!node.geometry.boundingBox) return;

      const meshToHead = new THREE.Matrix4().multiplyMatrices(invHeadMatrix, node.matrixWorld);
      const b = node.geometry.boundingBox;
      for (const x of [b.min.x, b.max.x]) {
        for (const y of [b.min.y, b.max.y]) {
          for (const z of [b.min.z, b.max.z]) {
            corner.set(x, y, z).applyMatrix4(meshToHead);
            localBox.expandByPoint(corner);
          }
        }
      }
    });

    if (localBox.isEmpty()) return;

    const pivotLocal = pivotWorld.clone().applyMatrix4(invHeadMatrix);
    const localCenter = new THREE.Vector3();
    localBox.getCenter(localCenter);

    // Choose whichever end along local X/Y extends farthest from the pivot shaft
    const distMinX = Math.abs(localBox.min.x - pivotLocal.x);
    const distMaxX = Math.abs(localBox.max.x - pivotLocal.x);
    const distMinY = Math.abs(localBox.min.y - pivotLocal.y);
    const distMaxY = Math.abs(localBox.max.y - pivotLocal.y);

    const tipLocal = new THREE.Vector3(localCenter.x, localCenter.y, localCenter.z);
    const dirLocal = new THREE.Vector3();

    if (Math.max(distMinX, distMaxX) >= Math.max(distMinY, distMaxY)) {
      if (distMinX >= distMaxX) {
        tipLocal.x = localBox.min.x;
        dirLocal.set(-1, 0, 0);
      } else {
        tipLocal.x = localBox.max.x;
        dirLocal.set(1, 0, 0);
      }
    } else {
      if (distMinY >= distMaxY) {
        tipLocal.y = localBox.min.y;
        dirLocal.set(0, -1, 0);
      } else {
        tipLocal.y = localBox.max.y;
        dirLocal.set(0, 1, 0);
      }
    }

    // Refine the nozzle center by bounding only the vertices right at the extreme tip
    // (so the mist starts dead-center in the nozzle opening instead of the head's mid-height).
    const tipBox = new THREE.Box3();
    const span = localBox.max[dirLocal.x !== 0 ? 'x' : 'y'] - localBox.min[dirLocal.x !== 0 ? 'x' : 'y'];
    const tolerance = Math.max(span * 0.01, 0.0005);
    const v = new THREE.Vector3();

    sprayHead.traverse((node) => {
      if (!node.isMesh || !node.geometry?.attributes?.position) return;
      const posAttr = node.geometry.attributes.position;
      const meshToHead = new THREE.Matrix4().multiplyMatrices(invHeadMatrix, node.matrixWorld);

      for (let i = 0; i < posAttr.count; i++) {
        v.fromBufferAttribute(posAttr, i).applyMatrix4(meshToHead);
        const distToTip =
          dirLocal.x !== 0
            ? Math.abs(v.x - tipLocal.x)
            : Math.abs(v.y - tipLocal.y);
        if (distToTip <= tolerance) {
          tipBox.expandByPoint(v);
        }
      }
    });

    if (!tipBox.isEmpty()) {
      tipBox.getCenter(tipLocal);
    }

    const nozzleTip = new THREE.Object3D();
    nozzleTip.name = 'Nozzle_Tip_Anchor';
    nozzleTip.position.copy(tipLocal);
    sprayHead.add(nozzleTip);

    const nozzleDirAnchor = new THREE.Object3D();
    nozzleDirAnchor.name = 'Nozzle_Direction_Anchor';
    nozzleDirAnchor.position.copy(tipLocal).add(dirLocal);
    sprayHead.add(nozzleDirAnchor);

    this.nozzleTip = nozzleTip;
    this.nozzleDirAnchor = nozzleDirAnchor;

    console.log('[SmartSpray] Nozzle tip anchor (Part 2 local):', formatVec3(tipLocal));
    console.log('[SmartSpray] Nozzle direction (Part 2 local):', formatVec3(dirLocal));
  }

  /**
   * Writes the live world-space nozzle tip position and unit outward direction
   * into the provided vectors. Returns false if the nozzle anchor is unavailable.
   */
  getNozzleWorldTransform(outPosition, outDirection) {
    if (!this.nozzleTip || !this.nozzleDirAnchor) return false;

    this.nozzleTip.updateWorldMatrix(true, false);
    this.nozzleDirAnchor.updateWorldMatrix(true, false);

    this.nozzleTip.getWorldPosition(outPosition);
    this.nozzleDirAnchor.getWorldPosition(outDirection);
    outDirection.sub(outPosition).normalize();
    return true;
  }

  setSpraying(active) {
    this.isSpraying = Boolean(active);
  }

  getAngleDegrees() {
    return THREE.MathUtils.radToDeg(this.currentAngleRad);
  }

  update(deltaTime) {
    if (!this.pivotGroup || !this.isSpraying) return;

    this.phase += this.angularSpeed * deltaTime;
    this.currentAngleRad = Math.sin(this.phase) * this.amplitudeRad;
    this.pivotGroup.rotation.z = this.currentAngleRad;
  }
}
