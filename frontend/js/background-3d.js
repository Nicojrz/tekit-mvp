/* ========================================================
   TEKIT - FONDO 3D ANIMADO (THREE.JS)
   ======================================================== */
(function () {
  'use strict';

  if (typeof THREE === 'undefined') {
    console.warn('[Tekit-3D] Three.js no cargado; omitiendo fondo 3D.');
    return;
  }

  const state = {
    mouseX: 0,
    mouseY: 0
  };

  window.addEventListener('mousemove', (e) => {
    state.mouseX = (e.clientX / window.innerWidth) * 2 - 1;
    state.mouseY = -(e.clientY / window.innerHeight) * 2 + 1;
  }, { passive: true });

  // ======================================================
  // FONDO 3D: RED NEURONAL ANIMADA (DETRÁS DEL CHAT)
  // ======================================================
  function initBackground3D() {
    const canvas = document.getElementById('tk-3d-bg-canvas');
    if (!canvas) return;

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'high-performance' });
    } catch (e) {
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(window.innerWidth, window.innerHeight);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(55, window.innerWidth / window.innerHeight, 0.1, 100);
    camera.position.set(0, 0, 16);

    const NODE_COUNT = 86;
    const positions = new Float32Array(NODE_COUNT * 3);
    const velocities = [];

    for (let i = 0; i < NODE_COUNT; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 30;
      positions[i * 3 + 1] = (Math.random() - 0.5) * 18;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 12 - 4;
      velocities.push({
        x: (Math.random() - 0.5) * 0.011,
        y: (Math.random() - 0.5) * 0.011,
        z: (Math.random() - 0.5) * 0.008
      });
    }

    const pointsGeo = new THREE.BufferGeometry();
    pointsGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const pointsMat = new THREE.PointsMaterial({ color: 0xfacc15, size: 0.16, transparent: true, opacity: 0.88 });
    scene.add(new THREE.Points(pointsGeo, pointsMat));

    const linePositions = new Float32Array(NODE_COUNT * NODE_COUNT * 6);
    const lineGeo = new THREE.BufferGeometry();
    lineGeo.setAttribute('position', new THREE.BufferAttribute(linePositions, 3));
    const lineMat = new THREE.LineBasicMaterial({ color: 0xf97316, transparent: true, opacity: 0.34 });
    scene.add(new THREE.LineSegments(lineGeo, lineMat));

    window.addEventListener('resize', () => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    });

    function animate() {
      requestAnimationFrame(animate);

      camera.position.x += (state.mouseX * 1.2 - camera.position.x) * 0.04;
      camera.position.y += (state.mouseY * 0.9 - camera.position.y) * 0.04;
      camera.lookAt(0, 0, -2);

      const posAttr = pointsGeo.attributes.position;
      for (let i = 0; i < NODE_COUNT; i++) {
        let x = posAttr.getX(i) + velocities[i].x;
        let y = posAttr.getY(i) + velocities[i].y;
        let z = posAttr.getZ(i) + velocities[i].z;

        if (x > 16 || x < -16) velocities[i].x *= -1;
        if (y > 10 || y < -10) velocities[i].y *= -1;
        if (z > 3 || z < -12) velocities[i].z *= -1;
        posAttr.setXYZ(i, x, y, z);
      }
      posAttr.needsUpdate = true;

      let ptr = 0;
      const thresholdSq = 18.5;
      for (let i = 0; i < NODE_COUNT; i++) {
        const ax = posAttr.getX(i), ay = posAttr.getY(i), az = posAttr.getZ(i);
        for (let j = i + 1; j < NODE_COUNT; j++) {
          const bx = posAttr.getX(j), by = posAttr.getY(j), bz = posAttr.getZ(j);
          const dx = ax - bx, dy = ay - by, dz = az - bz;
          if (dx * dx + dy * dy + dz * dz < thresholdSq) {
            linePositions[ptr++] = ax;
            linePositions[ptr++] = ay;
            linePositions[ptr++] = az;
            linePositions[ptr++] = bx;
            linePositions[ptr++] = by;
            linePositions[ptr++] = bz;
          }
        }
      }
      lineGeo.setDrawRange(0, ptr / 3);
      lineGeo.attributes.position.needsUpdate = true;

      renderer.render(scene, camera);
    }
    animate();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initBackground3D);
  } else {
    initBackground3D();
  }
})();
