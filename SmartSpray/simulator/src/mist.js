import * as THREE from 'three';

/**
 * Lightweight GPU-rendered mist particle system using a pooled BufferGeometry
 * and a small custom ShaderMaterial so each particle expands and fades out
 * independently as it spreads from the nozzle.
 */
export class MistSystem {
  constructor(
    scene,
    {
      maxParticles = 1800,
      emissionRate = 480, // particles per second
      scale = 0.45, // reference assembly size for proportional mist scale
    } = {}
  ) {
    this.scene = scene;
    this.maxParticles = maxParticles;
    this.emissionRate = emissionRate;
    this.scale = Math.max(scale, 0.05);

    this.active = false;
    this.spawnAccumulator = 0;

    // Per-particle CPU state pools (no per-frame allocations)
    this.positions = new Float32Array(maxParticles * 3);
    this.velocities = new Float32Array(maxParticles * 3);
    this.ages = new Float32Array(maxParticles);
    this.lifetimes = new Float32Array(maxParticles);
    this.alphas = new Float32Array(maxParticles);
    this.sizes = new Float32Array(maxParticles);
    this.baseSizes = new Float32Array(maxParticles);
    this.alive = new Uint8Array(maxParticles);
    this.nextIndex = 0;

    // Scratch vectors
    this._right = new THREE.Vector3();
    this._up = new THREE.Vector3();
    this._refUp = new THREE.Vector3(0, 1, 0);
    this._dir = new THREE.Vector3();

    this.geometry = new THREE.BufferGeometry();
    this.geometry.setAttribute('position', new THREE.BufferAttribute(this.positions, 3));
    this.geometry.setAttribute('aAlpha', new THREE.BufferAttribute(this.alphas, 1));
    this.geometry.setAttribute('aSize', new THREE.BufferAttribute(this.sizes, 1));

    this.texture = createSoftMistTexture();

    this.material = new THREE.ShaderMaterial({
      uniforms: {
        uMap: { value: this.texture },
        uColor: { value: new THREE.Color(0xdbeafe) },
      },
      vertexShader: /* glsl */ `
        attribute float aAlpha;
        attribute float aSize;
        varying float vAlpha;

        void main() {
          vAlpha = aAlpha;
          vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = aSize * (300.0 / max(-mvPosition.z, 0.05));
          gl_Position = projectionMatrix * mvPosition;
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uMap;
        uniform vec3 uColor;
        varying float vAlpha;

        void main() {
          if (vAlpha <= 0.004) discard;
          vec4 tex = texture2D(uMap, gl_PointCoord);
          float alpha = tex.a * vAlpha;
          if (alpha <= 0.004) discard;
          gl_FragColor = vec4(uColor, alpha);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });

    this.points = new THREE.Points(this.geometry, this.material);
    this.points.name = 'SmartSpray_Mist_Particles';
    this.points.frustumCulled = false;
    this.scene.add(this.points);
  }

  setScale(scale) {
    this.scale = Math.max(scale, 0.05);
  }

  setActive(active) {
    this.active = Boolean(active);
    if (!this.active) {
      this.spawnAccumulator = 0;
    }
  }

  _spawnParticle(origin, direction) {
    const idx = this.nextIndex;
    this.nextIndex = (this.nextIndex + 1) % this.maxParticles;

    const i3 = idx * 3;
    const s = this.scale;

    // Build orthonormal basis around the spray direction for cone spread
    this._dir.copy(direction).normalize();
    if (Math.abs(this._dir.dot(this._refUp)) > 0.95) {
      this._right.set(1, 0, 0).cross(this._dir).normalize();
    } else {
      this._right.copy(this._refUp).cross(this._dir).normalize();
    }
    this._up.copy(this._dir).cross(this._right).normalize();

    // Small radial jitter right at the nozzle tip
    const jitterRadius = s * 0.012 * Math.random();
    const jitterAngle = Math.random() * Math.PI * 2;
    this.positions[i3] =
      origin.x +
      this._right.x * Math.cos(jitterAngle) * jitterRadius +
      this._up.x * Math.sin(jitterAngle) * jitterRadius;
    this.positions[i3 + 1] =
      origin.y +
      this._right.y * Math.cos(jitterAngle) * jitterRadius +
      this._up.y * Math.sin(jitterAngle) * jitterRadius;
    this.positions[i3 + 2] =
      origin.z +
      this._right.z * Math.cos(jitterAngle) * jitterRadius +
      this._up.z * Math.sin(jitterAngle) * jitterRadius;

    // Conical spray velocity (~22° half-angle spread at outer edge)
    const spreadAngle = Math.pow(Math.random(), 0.7) * THREE.MathUtils.degToRad(22);
    const phi = Math.random() * Math.PI * 2;
    const sinSpread = Math.sin(spreadAngle);
    const cosSpread = Math.cos(spreadAngle);

    const speed = s * (1.25 + Math.random() * 0.95);
    const vx =
      this._dir.x * cosSpread +
      (this._right.x * Math.cos(phi) + this._up.x * Math.sin(phi)) * sinSpread;
    const vy =
      this._dir.y * cosSpread +
      (this._right.y * Math.cos(phi) + this._up.y * Math.sin(phi)) * sinSpread;
    const vz =
      this._dir.z * cosSpread +
      (this._right.z * Math.cos(phi) + this._up.z * Math.sin(phi)) * sinSpread;

    this.velocities[i3] = vx * speed;
    this.velocities[i3 + 1] = vy * speed;
    this.velocities[i3 + 2] = vz * speed;

    this.ages[idx] = 0;
    this.lifetimes[idx] = 1.0 + Math.random() * 0.95;
    this.baseSizes[idx] = s * (0.045 + Math.random() * 0.04);
    this.sizes[idx] = this.baseSizes[idx];
    this.alphas[idx] = 0;
    this.alive[idx] = 1;
  }

  update(deltaTime, emitterWorldPosition, emitterWorldDirection) {
    // 1. Emit new mist particles only while spraying is active
    if (this.active && emitterWorldPosition && emitterWorldDirection) {
      this.spawnAccumulator += this.emissionRate * deltaTime;
      const toSpawn = Math.floor(this.spawnAccumulator);
      this.spawnAccumulator -= toSpawn;

      for (let i = 0; i < toSpawn; i++) {
        this._spawnParticle(emitterWorldPosition, emitterWorldDirection);
      }
    }

    // 2. Simulate movement, expansion, drag, drift, and fade-out
    const drag = Math.exp(-1.9 * deltaTime);
    const gravity = -this.scale * 0.08;
    const turbulence = this.scale * 0.25;

    for (let i = 0; i < this.maxParticles; i++) {
      if (!this.alive[i]) continue;

      this.ages[i] += deltaTime;
      const lifeRatio = this.ages[i] / this.lifetimes[i];

      if (lifeRatio >= 1.0) {
        this.alive[i] = 0;
        this.alphas[i] = 0;
        continue;
      }

      const i3 = i * 3;

      // Air drag slows fine droplets so they hang and disperse naturally
      this.velocities[i3] *= drag;
      this.velocities[i3 + 1] = this.velocities[i3 + 1] * drag + gravity * deltaTime;
      this.velocities[i3 + 2] *= drag;

      // Subtle random air drift
      this.velocities[i3] += (Math.random() - 0.5) * turbulence * deltaTime;
      this.velocities[i3 + 1] += (Math.random() - 0.45) * turbulence * deltaTime;
      this.velocities[i3 + 2] += (Math.random() - 0.5) * turbulence * deltaTime;

      this.positions[i3] += this.velocities[i3] * deltaTime;
      this.positions[i3 + 1] += this.velocities[i3 + 1] * deltaTime;
      this.positions[i3 + 2] += this.velocities[i3 + 2] * deltaTime;

      // Expand puff gradually as it moves away from nozzle
      this.sizes[i] = this.baseSizes[i] * (1.0 + lifeRatio * 4.5);

      // Quick fade-in near the nozzle, smooth fade-out as mist dissipates
      const fadeIn = Math.min(lifeRatio / 0.12, 1.0);
      const fadeOut = Math.pow(1.0 - lifeRatio, 1.85);
      this.alphas[i] = fadeIn * fadeOut * 0.34;
    }

    this.geometry.attributes.position.needsUpdate = true;
    this.geometry.attributes.aAlpha.needsUpdate = true;
    this.geometry.attributes.aSize.needsUpdate = true;
  }

  getActiveParticleCount() {
    let count = 0;
    for (let i = 0; i < this.maxParticles; i++) {
      if (this.alive[i]) count += 1;
    }
    return count;
  }

  dispose() {
    this.scene.remove(this.points);
    this.geometry.dispose();
    this.material.dispose();
    this.texture.dispose();
  }
}

function createSoftMistTexture() {
  const size = 64;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  const center = size / 2;
  const gradient = ctx.createRadialGradient(center, center, 0, center, center, center);
  gradient.addColorStop(0.0, 'rgba(255, 255, 255, 1.0)');
  gradient.addColorStop(0.35, 'rgba(240, 249, 255, 0.55)');
  gradient.addColorStop(0.7, 'rgba(224, 242, 254, 0.16)');
  gradient.addColorStop(1.0, 'rgba(224, 242, 254, 0.0)');

  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);

  const texture = new THREE.CanvasTexture(canvas);
  texture.needsUpdate = true;
  return texture;
}
