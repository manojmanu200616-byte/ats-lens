// Three.js + Adaptive Light/Dark GLSL Ink-Silk Particle Field & 3D Signal Topology Orb

export async function initWebGLScenes(initialTheme = "dark") {
  let THREE;
  try {
    THREE = await import("https://esm.sh/three@0.170.0");
  } catch (err) {
    console.warn("Three.js CDN unavailable; running without WebGL.", err);
    return {
      setScoreAccent: () => {},
      updateOrbSignals: () => {},
      setTheme: () => {},
    };
  }

  let isDark = initialTheme === "dark";
  const bgCanvas = document.getElementById("webgl-bg");
  let bgRenderer = null;
  const targetAccent = new THREE.Color(isDark ? 0xc9a96e : 0x8c6b32);
  const currentAccent = new THREE.Color(isDark ? 0xc9a96e : 0x8c6b32);
  const pointer = new THREE.Vector2(0, 0);

  if (bgCanvas) {
    try {
      bgRenderer = new THREE.WebGLRenderer({ canvas: bgCanvas, alpha: true, antialias: true, powerPreference: "high-performance" });
      bgRenderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      bgRenderer.setSize(window.innerWidth, window.innerHeight);
    } catch {
      bgRenderer = null;
    }
  }

  const bgScene = new THREE.Scene();
  const bgCamera = new THREE.PerspectiveCamera(48, window.innerWidth / window.innerHeight, 0.1, 100);
  bgCamera.position.set(0, 3.6, 9.2);
  bgCamera.lookAt(0, -0.6, 0);

  const cols = 58;
  const rows = 38;
  const count = cols * rows;
  const positions = new Float32Array(count * 3);
  const seeds = new Float32Array(count);

  let idx = 0;
  for (let i = 0; i < cols; i++) {
    for (let j = 0; j < rows; j++) {
      positions[idx * 3] = (i - cols / 2) * 0.31;
      positions[idx * 3 + 1] = 0;
      positions[idx * 3 + 2] = (j - rows / 2) * 0.31;
      seeds[idx] = i * 0.15 + j * 0.21;
      idx++;
    }
  }

  const bgGeo = new THREE.BufferGeometry();
  bgGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  bgGeo.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));

  const bgMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: isDark ? THREE.AdditiveBlending : THREE.NormalBlending,
    uniforms: {
      uTime: { value: 0 },
      uMouse: { value: new THREE.Vector2(0, 0) },
      uAccent: { value: currentAccent },
      uDark: { value: isDark ? 1.0 : 0.0 },
    },
    vertexShader: `
      uniform float uTime;
      uniform vec2 uMouse;
      attribute float aSeed;
      varying float vElev;
      varying float vDist;

      void main() {
        vec3 pos = position;
        float waveA = sin(pos.x * 0.45 + uTime * 0.25) * cos(pos.z * 0.38 + uTime * 0.2);
        float waveB = sin((pos.x + pos.z) * 0.28 - uTime * 0.18 + aSeed * 0.06) * 0.35;
        vec2 mWorld = uMouse * vec2(7.0, 4.5);
        float dMouse = length(pos.xz - mWorld);
        float ripple = exp(-dMouse * 0.42) * sin(dMouse * 2.0 - uTime * 1.4) * 0.28;

        pos.y = waveA * 0.48 + waveB + ripple - 1.2;
        vElev = pos.y;
        vDist = length(pos.xz);

        vec4 mvPosition = modelViewMatrix * vec4(pos, 1.0);
        gl_Position = projectionMatrix * mvPosition;
        gl_PointSize = clamp(15.0 / -mvPosition.z, 1.0, 3.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uAccent;
      uniform float uDark;
      varying float vElev;
      varying float vDist;

      void main() {
        vec2 c = gl_PointCoord - vec2(0.5);
        float r = length(c);
        if (r > 0.5) discard;

        float fade = smoothstep(10.8, 1.6, vDist);
        float intensity = smoothstep(-1.8, 0.25, vElev);

        vec3 lightNeutral = vec3(0.14, 0.14, 0.17);
        vec3 darkNeutral = vec3(0.36, 0.40, 0.50);
        vec3 neutral = mix(lightNeutral, darkNeutral, uDark);
        vec3 col = mix(neutral, uAccent, 0.22 + intensity * 0.45);

        float baseAlpha = mix(0.16, 0.22, uDark);
        float peakAlpha = mix(0.28, 0.42, uDark);
        float alpha = (1.0 - r * 2.0) * fade * (baseAlpha + intensity * peakAlpha);
        gl_FragColor = vec4(col, alpha);
      }
    `,
  });

  const bgPoints = new THREE.Points(bgGeo, bgMat);
  bgScene.add(bgPoints);

  // 2. Interactive 3D Signal Topology Orb (#webgl-orb)
  const orbCanvas = document.getElementById("webgl-orb");
  let orbRenderer = null;
  let orbScene = null;
  let orbCamera = null;
  let outerMesh = null;
  let innerMesh = null;
  let basePositions = null;
  let orbSignalAmp = 0.14;

  if (orbCanvas) {
    try {
      orbRenderer = new THREE.WebGLRenderer({ canvas: orbCanvas, alpha: true, antialias: true });
      const w = orbCanvas.clientWidth || 300;
      const h = orbCanvas.clientHeight || 250;
      orbRenderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      orbRenderer.setSize(w, h, false);

      orbScene = new THREE.Scene();
      orbCamera = new THREE.PerspectiveCamera(44, w / h, 0.1, 50);
      orbCamera.position.z = 4.2;

      const outerGeo = new THREE.IcosahedronGeometry(1.32, 2);
      basePositions = new Float32Array(outerGeo.attributes.position.array);
      const outerMat = new THREE.MeshBasicMaterial({
        color: isDark ? 0xc9a96e : 0x8c6b32,
        wireframe: true,
        transparent: true,
        opacity: isDark ? 0.38 : 0.30,
      });
      outerMesh = new THREE.Mesh(outerGeo, outerMat);

      const innerGeo = new THREE.IcosahedronGeometry(0.75, 1);
      const innerMat = new THREE.MeshBasicMaterial({
        color: isDark ? 0x9a9da6 : 0x5a5d66,
        wireframe: true,
        transparent: true,
        opacity: isDark ? 0.30 : 0.24,
      });
      innerMesh = new THREE.Mesh(innerGeo, innerMat);
      orbScene.add(outerMesh, innerMesh);
    } catch {
      orbRenderer = null;
    }
  }

  window.addEventListener("pointermove", (e) => {
    pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
    pointer.y = -(e.clientY / window.innerHeight) * 2 + 1;
  });

  window.addEventListener("resize", () => {
    if (bgRenderer) {
      bgCamera.aspect = window.innerWidth / window.innerHeight;
      bgCamera.updateProjectionMatrix();
      bgRenderer.setSize(window.innerWidth, window.innerHeight);
    }
    if (orbRenderer && orbCanvas) {
      const w = orbCanvas.clientWidth || 300;
      const h = orbCanvas.clientHeight || 250;
      orbCamera.aspect = w / h;
      orbCamera.updateProjectionMatrix();
      orbRenderer.setSize(w, h, false);
    }
  });

  const clock = new THREE.Clock();

  function animate() {
    requestAnimationFrame(animate);
    const t = clock.getElapsedTime();

    currentAccent.lerp(targetAccent, 0.05);
    bgMat.uniforms.uTime.value = t;
    bgMat.uniforms.uMouse.value.lerp(pointer, 0.06);

    if (bgRenderer) {
      bgCamera.position.x += (pointer.x * 0.4 - bgCamera.position.x) * 0.03;
      bgCamera.lookAt(0, -0.6, 0);
      bgRenderer.render(bgScene, bgCamera);
    }

    if (orbRenderer && outerMesh && innerMesh && orbCanvas.offsetParent !== null) {
      const w = orbCanvas.clientWidth;
      const h = orbCanvas.clientHeight;
      if (w > 0 && h > 0 && orbCanvas.width !== Math.floor(w * Math.min(devicePixelRatio, 2))) {
        orbCamera.aspect = w / h;
        orbCamera.updateProjectionMatrix();
        orbRenderer.setSize(w, h, false);
      }

      const posAttr = outerMesh.geometry.attributes.position;
      for (let i = 0; i < posAttr.count; i++) {
        const bx = basePositions[i * 3];
        const by = basePositions[i * 3 + 1];
        const bz = basePositions[i * 3 + 2];
        const n = 1 + Math.sin(bx * 2.5 + t * 1.3) * Math.cos(by * 2.3 - t * 1.0) * orbSignalAmp;
        posAttr.setXYZ(i, bx * n, by * n, bz * n);
      }
      posAttr.needsUpdate = true;

      outerMesh.rotation.y = t * 0.25 + pointer.x * 0.4;
      outerMesh.rotation.x = Math.sin(t * 0.18) * 0.18 + pointer.y * 0.25;
      outerMesh.material.color.copy(currentAccent);

      innerMesh.rotation.y = -t * 0.38;
      innerMesh.rotation.z = t * 0.16;
      orbRenderer.render(orbScene, orbCamera);
    }
  }

  animate();

  return {
    setTheme(theme) {
      isDark = theme === "dark";
      bgMat.uniforms.uDark.value = isDark ? 1.0 : 0.0;
      bgMat.blending = isDark ? THREE.AdditiveBlending : THREE.NormalBlending;
      bgMat.needsUpdate = true;
      if (outerMesh && innerMesh) {
        outerMesh.material.opacity = isDark ? 0.38 : 0.30;
        innerMesh.material.color.setHex(isDark ? 0x9a9da6 : 0x5a5d66);
      }
    },
    setScoreAccent(score) {
      if (score >= 82) {
        targetAccent.setHex(isDark ? 0x4ea885 : 0x1f7a59);
      } else if (score >= 65) {
        targetAccent.setHex(isDark ? 0xc9a96e : 0x8c6b32);
      } else if (score >= 50) {
        targetAccent.setHex(isDark ? 0xc99449 : 0x9c6b21);
      } else {
        targetAccent.setHex(isDark ? 0xc75f6f : 0xa33b4b);
      }
    },
    updateOrbSignals(avgScore) {
      orbSignalAmp = 0.07 + ((100 - Math.min(100, Math.max(0, avgScore))) / 100) * 0.24;
    },
  };
}
