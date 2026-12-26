/* 哆啦A梦统一形象渲染引擎：支持 SVG / 3D (Three.js + GLB/VRM + 离线 2.5D 回退) / Live2D (#6) */
(() => {
  class AvatarAdapter {
    constructor(name) {
      this.name = name;
      this.emotion = "neutral";
      this.mouthLevel = 0;
      this.lookX = 0;
      this.lookY = 0;
    }
    mount(_container) {}
    unmount() {}
    setEmotion(emotion) {
      this.emotion = emotion || "neutral";
    }
    setMouthOpen(level) {
      this.mouthLevel = Math.max(0, Math.min(1, Number(level) || 0));
    }
    lookAt(nx, ny) {
      this.lookX = Math.max(-1, Math.min(1, Number(nx) || 0));
      this.lookY = Math.max(-1, Math.min(1, Number(ny) || 0));
    }
    playAction(_action) {}
  }

  // 1. 默认零依赖 SVG 动态形象适配器
  class SvgAvatarAdapter extends AvatarAdapter {
    constructor(svgEl, stageEl) {
      super("svg");
      this.svgEl = svgEl;
      this.stageEl = stageEl;
      this.pupilLeft = document.getElementById("pupilLeft");
      this.pupilRight = document.getElementById("pupilRight");
      this.mouthOpenGroup = document.getElementById("mouthOpenGroup");
      this._blinkTimer = null;
      this._mounted = false;
    }

    mount(_container) {
      this._mounted = true;
      if (this.svgEl) this.svgEl.classList.remove("hidden");
      this._scheduleBlink();
    }

    unmount() {
      this._mounted = false;
      if (this._blinkTimer) {
        clearTimeout(this._blinkTimer);
        this._blinkTimer = null;
      }
      if (this.svgEl) this.svgEl.classList.add("hidden");
    }

    _scheduleBlink() {
      if (!this._mounted || !this.svgEl) return;
      const delay = 2600 + Math.random() * 3400;
      this._blinkTimer = setTimeout(() => {
        if (!this._mounted) return;
        this.svgEl.classList.add("blinking");
        setTimeout(() => {
          if (this.svgEl) this.svgEl.classList.remove("blinking");
          this._scheduleBlink();
        }, 150);
      }, delay);
    }

    setEmotion(emotion) {
      super.setEmotion(emotion);
      if (this.stageEl) this.stageEl.dataset.emotion = this.emotion;
    }

    setMouthOpen(level) {
      super.setMouthOpen(level);
      if (!this.stageEl || !this.mouthOpenGroup) return;
      if (this.mouthLevel > 0.02) {
        this.stageEl.classList.add("speaking");
        const scaleY = (0.2 + this.mouthLevel * 0.95).toFixed(2);
        this.mouthOpenGroup.style.transform = `scaleY(${scaleY})`;
      } else {
        this.stageEl.classList.remove("speaking");
        this.mouthOpenGroup.style.transform = "scaleY(0.2)";
      }
    }

    lookAt(nx, ny) {
      super.lookAt(nx, ny);
      const ox = (this.lookX * 5.5).toFixed(2);
      const oy = (this.lookY * 4.5).toFixed(2);
      if (this.pupilLeft) this.pupilLeft.style.transform = `translate(${ox}px, ${oy}px)`;
      if (this.pupilRight) this.pupilRight.style.transform = `translate(${ox}px, ${oy}px)`;
    }

    playAction(action) {
      if (action === "pocket" || action === "dorayaki" || action === "happy") {
        this.setEmotion(action);
      }
    }
  }

  // 2. 3D 渲染适配器：优先尝试 Three.js（支持自定义 .glb/.vrm），离线自动使用球形着色 Canvas 2.5D 回退
  class ThreeDProceduralAvatarAdapter extends AvatarAdapter {
    constructor(stageEl, modelUrl = "", onStatus = null) {
      super("3d");
      this.stageEl = stageEl;
      this.modelUrl = (modelUrl || "").trim();
      this.onStatus = onStatus;
      this._wrap = null;
      this._rafId = null;
      this._mounted = false;
      this._backend = "canvas"; // canvas | three
      this._threeCtx = null;
      this._canvas = null;
      this._actionBoost = 0;
      this._startTime = performance.now();
    }

    mount(container) {
      this._mounted = true;
      this._wrap = document.createElement("div");
      this._wrap.className = "avatar-3d-wrap";
      container.appendChild(this._wrap);

      this._canvas = document.createElement("canvas");
      this._canvas.width = 260;
      this._canvas.height = 270;
      this._canvas.className = "avatar-3d-canvas";
      this._wrap.appendChild(this._canvas);

      // 先立即启动离线 2.5D 球体着色渲染，保证零白屏；同时后台尝试加载 Three.js
      this._startCanvasLoop();
      this._tryUpgradeToThreeJS().catch(() => {
        if (this.onStatus && this._mounted) {
          this.onStatus("3D 模式（离线球体着色引擎）");
        }
      });
    }

    unmount() {
      this._mounted = false;
      if (this._rafId) {
        cancelAnimationFrame(this._rafId);
        this._rafId = null;
      }
      if (this._threeCtx && this._threeCtx.renderer) {
        try {
          this._threeCtx.renderer.dispose();
        } catch (_) {}
      }
      this._threeCtx = null;
      if (this._wrap && this._wrap.parentNode) {
        this._wrap.parentNode.removeChild(this._wrap);
      }
      this._wrap = null;
      this._canvas = null;
    }

    playAction(action) {
      super.playAction(action);
      this._actionBoost = 1.0;
      if (action === "pocket" || action === "dorayaki" || action === "happy") {
        this.setEmotion(action);
      }
    }

    async _tryUpgradeToThreeJS() {
      const THREE = await import(
        "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js"
      );
      if (!this._mounted || !this._wrap) return;

      const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
      renderer.setSize(260, 270);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(38, 260 / 270, 0.1, 100);
      camera.position.set(0, 0.25, 5.2);

      const hemi = new THREE.HemisphereLight(0xffffff, 0x3b82f6, 1.15);
      scene.add(hemi);
      const dir = new THREE.DirectionalLight(0xffffff, 1.2);
      dir.position.set(3, 5, 4);
      scene.add(dir);

      const root = new THREE.Group();
      scene.add(root);

      let head = null;
      let leftArm = null;
      let rightArm = null;
      let mouthMesh = null;
      let pocketGlow = null;
      let loadedCustom = false;

      if (this.modelUrl) {
        try {
          const { GLTFLoader } = await import(
            "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/loaders/GLTFLoader.js"
          );
          const loader = new GLTFLoader();
          const gltf = await loader.loadAsync(this.modelUrl);
          if (!this._mounted) return;
          root.add(gltf.scene);
          loadedCustom = true;
        } catch (err) {
          console.warn("外部 3D 模型加载失败，回退内置程序化哆啦A梦:", err);
        }
      }

      if (!loadedCustom) {
        const blueMat = new THREE.MeshStandardMaterial({
          color: 0x0096e6,
          roughness: 0.28,
          metalness: 0.05,
        });
        const whiteMat = new THREE.MeshStandardMaterial({
          color: 0xffffff,
          roughness: 0.35,
        });
        const redMat = new THREE.MeshStandardMaterial({
          color: 0xe63946,
          roughness: 0.22,
        });
        const goldMat = new THREE.MeshStandardMaterial({
          color: 0xffd23f,
          roughness: 0.25,
          metalness: 0.65,
        });
        const blackMat = new THREE.MeshStandardMaterial({ color: 0x1e293b });

        // 头部组
        head = new THREE.Group();
        head.position.set(0, 0.78, 0);
        const headSphere = new THREE.Mesh(new THREE.SphereGeometry(0.95, 32, 24), blueMat);
        head.add(headSphere);

        const faceMask = new THREE.Mesh(new THREE.SphereGeometry(0.82, 28, 22), whiteMat);
        faceMask.position.set(0, -0.09, 0.25);
        faceMask.scale.set(1.02, 0.92, 0.85);
        head.add(faceMask);

        const eyeGeo = new THREE.SphereGeometry(0.2, 18, 16);
        const eyeL = new THREE.Mesh(eyeGeo, whiteMat);
        eyeL.position.set(-0.2, 0.36, 0.82);
        eyeL.scale.set(0.95, 1.15, 0.6);
        const eyeR = eyeL.clone();
        eyeR.position.x = 0.2;
        head.add(eyeL, eyeR);

        const pupilGeo = new THREE.SphereGeometry(0.075, 12, 12);
        const pL = new THREE.Mesh(pupilGeo, blackMat);
        pL.position.set(-0.16, 0.37, 0.95);
        const pR = pL.clone();
        pR.position.x = 0.16;
        head.add(pL, pR);

        const nose = new THREE.Mesh(new THREE.SphereGeometry(0.13, 18, 16), redMat);
        nose.position.set(0, 0.14, 0.96);
        head.add(nose);

        mouthMesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.32, 18, 12, 0, Math.PI * 2, Math.PI * 0.5, Math.PI * 0.5),
          redMat
        );
        mouthMesh.position.set(0, -0.18, 0.8);
        mouthMesh.scale.set(1.1, 0.3, 0.35);
        head.add(mouthMesh);
        root.add(head);

        // 项圈 & 铃铛
        const collar = new THREE.Mesh(new THREE.TorusGeometry(0.62, 0.085, 14, 32), redMat);
        collar.rotation.x = Math.PI / 2;
        collar.position.set(0, -0.04, 0);
        root.add(collar);

        const bell = new THREE.Mesh(new THREE.SphereGeometry(0.16, 18, 16), goldMat);
        bell.position.set(0, -0.1, 0.68);
        root.add(bell);

        // 圆身体 & 肚子 & 四次元口袋
        const body = new THREE.Mesh(new THREE.SphereGeometry(0.76, 28, 22), blueMat);
        body.position.set(0, -0.68, 0);
        body.scale.set(1.0, 0.95, 0.9);
        root.add(body);

        const belly = new THREE.Mesh(new THREE.SphereGeometry(0.56, 24, 18), whiteMat);
        belly.position.set(0, -0.68, 0.33);
        belly.scale.set(0.95, 0.92, 0.62);
        root.add(belly);

        pocketGlow = new THREE.Mesh(
          new THREE.CircleGeometry(0.32, 24, Math.PI, Math.PI),
          new THREE.MeshBasicMaterial({ color: 0xffd23f, transparent: true, opacity: 0.0 })
        );
        pocketGlow.position.set(0, -0.68, 0.72);
        root.add(pocketGlow);

        // 左右手臂
        const armGeo = new THREE.CapsuleGeometry(0.14, 0.36, 8, 12);
        leftArm = new THREE.Mesh(armGeo, blueMat);
        leftArm.position.set(-0.82, -0.5, 0.1);
        leftArm.rotation.z = 0.65;
        const handL = new THREE.Mesh(new THREE.SphereGeometry(0.18, 14, 12), whiteMat);
        handL.position.set(0, -0.28, 0);
        leftArm.add(handL);

        rightArm = new THREE.Mesh(armGeo, blueMat);
        rightArm.position.set(0.82, -0.5, 0.1);
        rightArm.rotation.z = -0.65;
        const handR = handL.clone();
        rightArm.add(handR);
        root.add(leftArm, rightArm);

        // 双脚
        const footGeo = new THREE.SphereGeometry(0.24, 16, 12);
        const footL = new THREE.Mesh(footGeo, whiteMat);
        footL.position.set(-0.34, -1.36, 0.14);
        footL.scale.set(1.0, 0.55, 1.35);
        const footR = footL.clone();
        footR.position.x = 0.34;
        root.add(footL, footR);
      }

      if (this._rafId) cancelAnimationFrame(this._rafId);
      if (this._canvas) this._canvas.remove();
      this._wrap.appendChild(renderer.domElement);
      this._backend = "three";
      this._threeCtx = { renderer, scene, camera, root, head, leftArm, rightArm, mouthMesh, pocketGlow };

      if (this.onStatus) {
        this.onStatus(loadedCustom ? "3D 模式（自定义 GLB/VRM）" : "3D 模式（Three.js 实时渲染）");
      }

      const animate = () => {
        if (!this._mounted || !this._threeCtx) return;
        const t = (performance.now() - this._startTime) / 1000;
        const bob = Math.sin(t * 2.2) * 0.06;
        root.position.y = bob + (this.emotion === "happy" || this.emotion === "dorayaki" ? Math.abs(Math.sin(t * 5)) * 0.14 : 0);

        const targetYaw = this.lookX * 0.45;
        const targetPitch = this.lookY * 0.25;
        const shake = this.emotion === "panic" ? Math.sin(t * 36) * 0.12 : 0;
        if (head) {
          head.rotation.y += (targetYaw + shake - head.rotation.y) * 0.12;
          head.rotation.x += (targetPitch - head.rotation.x) * 0.12;
        } else {
          root.rotation.y += (targetYaw + shake - root.rotation.y) * 0.12;
        }

        if (leftArm && rightArm) {
          const wave = this.emotion === "happy" || this.emotion === "dorayaki" ? Math.sin(t * 8) * 0.5 : Math.sin(t * 2) * 0.08;
          this._actionBoost *= 0.94;
          leftArm.rotation.z = 0.65 + wave + this._actionBoost * 0.45;
          rightArm.rotation.z = -0.65 - wave - (this.emotion === "pocket" ? 0.65 : this._actionBoost * 0.45);
        }
        if (mouthMesh) {
          const openY = 0.18 + this.mouthLevel * 0.95;
          mouthMesh.scale.y += (openY - mouthMesh.scale.y) * 0.35;
        }
        if (pocketGlow) {
          const targetOp = this.emotion === "pocket" ? 0.78 + Math.sin(t * 10) * 0.18 : 0;
          pocketGlow.material.opacity += (targetOp - pocketGlow.material.opacity) * 0.15;
        }
        renderer.render(scene, camera);
        this._rafId = requestAnimationFrame(animate);
      };
      this._rafId = requestAnimationFrame(animate);
    }

    _startCanvasLoop() {
      if (!this._canvas) return;
      const ctx = this._canvas.getContext("2d");
      const draw = () => {
        if (!this._mounted || this._backend !== "canvas" || !ctx) return;
        const t = (performance.now() - this._startTime) / 1000;
        const w = this._canvas.width;
        const h = this._canvas.height;
        ctx.clearRect(0, 0, w, h);

        const bounce = this.emotion === "happy" || this.emotion === "dorayaki" ? Math.abs(Math.sin(t * 5.2)) * 8 : Math.sin(t * 2.1) * 4;
        const shakeX = this.emotion === "panic" ? Math.sin(t * 40) * 5 : 0;
        const ox = w / 2 + shakeX;
        const oy = 110 - bounce;
        const lx = this.lookX * 9;
        const ly = this.lookY * 6;

        // 地面投影
        ctx.fillStyle = "rgba(0, 75, 130, 0.16)";
        ctx.beginPath();
        ctx.ellipse(w / 2, 248, 56, 10, 0, 0, Math.PI * 2);
        ctx.fill();

        // 身体立体球
        const bodyGrad = ctx.createRadialGradient(ox - 18, oy + 76, 12, ox, oy + 92, 68);
        bodyGrad.addColorStop(0, "#42c6ff");
        bodyGrad.addColorStop(0.65, "#0096e6");
        bodyGrad.addColorStop(1, "#005c99");
        ctx.fillStyle = bodyGrad;
        ctx.beginPath();
        ctx.ellipse(ox, oy + 92, 54, 52, 0, 0, Math.PI * 2);
        ctx.fill();

        // 白肚皮
        const bellyGrad = ctx.createRadialGradient(ox - 10, oy + 82, 8, ox, oy + 94, 42);
        bellyGrad.addColorStop(0, "#ffffff");
        bellyGrad.addColorStop(1, "#e2f1ff");
        ctx.fillStyle = bellyGrad;
        ctx.beginPath();
        ctx.ellipse(ox + lx * 0.25, oy + 96, 38, 34, 0, 0, Math.PI * 2);
        ctx.fill();

        // 四次元口袋
        ctx.fillStyle = this.emotion === "pocket" ? "#ffe477" : "#f8fbff";
        ctx.strokeStyle = "#1e293b";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(ox + lx * 0.28, oy + 95, 24, 0, Math.PI);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();

        // 立体蓝头
        const headGrad = ctx.createRadialGradient(ox - 24 + lx * 0.4, oy - 28 + ly * 0.4, 14, ox, oy, 76);
        headGrad.addColorStop(0, "#5ed1ff");
        headGrad.addColorStop(0.55, "#0096e6");
        headGrad.addColorStop(1, "#005a94");
        ctx.fillStyle = headGrad;
        ctx.beginPath();
        ctx.arc(ox, oy, 72, 0, Math.PI * 2);
        ctx.fill();

        // 白脸
        const faceGrad = ctx.createRadialGradient(ox - 10 + lx * 0.5, oy + ly * 0.4, 10, ox + lx * 0.35, oy + 12, 56);
        faceGrad.addColorStop(0, "#ffffff");
        faceGrad.addColorStop(1, "#e6f2ff");
        ctx.fillStyle = faceGrad;
        ctx.beginPath();
        ctx.ellipse(ox + lx * 0.35, oy + 10 + ly * 0.25, 56, 50, 0, 0, Math.PI * 2);
        ctx.fill();

        // 眼睛
        const eyeY = oy - 18 + ly * 0.4;
        [-14, 14].forEach((dx) => {
          ctx.fillStyle = "#ffffff";
          ctx.strokeStyle = "#1e293b";
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.ellipse(ox + dx + lx * 0.55, eyeY, 13, 16, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.fillStyle = this.emotion === "dorayaki" ? "#f59e0b" : "#1e293b";
          ctx.beginPath();
          ctx.arc(ox + dx + lx * 0.78, eyeY + ly * 0.25, this.emotion === "panic" ? 2.5 : 4.6, 0, Math.PI * 2);
          ctx.fill();
        });

        // 红鼻子高光
        const noseGrad = ctx.createRadialGradient(ox - 3 + lx * 0.75, oy - 2 + ly * 0.5, 2, ox + lx * 0.75, oy + ly * 0.5, 10);
        noseGrad.addColorStop(0, "#ff8b94");
        noseGrad.addColorStop(0.55, "#e63946");
        noseGrad.addColorStop(1, "#9b111e");
        ctx.fillStyle = noseGrad;
        ctx.beginPath();
        ctx.arc(ox + lx * 0.75, oy + ly * 0.5, 9.5, 0, Math.PI * 2);
        ctx.fill();

        // 嘴部开合
        ctx.fillStyle = "#d62839";
        ctx.strokeStyle = "#1e293b";
        ctx.lineWidth = 2;
        if (this.mouthLevel > 0.05) {
          ctx.beginPath();
          ctx.ellipse(ox + lx * 0.55, oy + 32 + ly * 0.25, 20, 6 + this.mouthLevel * 14, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else {
          ctx.beginPath();
          ctx.arc(ox + lx * 0.55, oy + 14 + ly * 0.25, 28, 0.25 * Math.PI, 0.75 * Math.PI);
          ctx.stroke();
        }

        // 项圈和金铃铛
        ctx.strokeStyle = "#e63946";
        ctx.lineWidth = 9;
        ctx.beginPath();
        ctx.arc(ox, oy + 20, 44, 0.24 * Math.PI, 0.76 * Math.PI);
        ctx.stroke();

        const bellGrad = ctx.createRadialGradient(ox - 3, oy + 58, 2, ox, oy + 62, 11);
        bellGrad.addColorStop(0, "#fff5a8");
        bellGrad.addColorStop(0.6, "#ffd23f");
        bellGrad.addColorStop(1, "#c8960c");
        ctx.fillStyle = bellGrad;
        ctx.beginPath();
        ctx.arc(ox, oy + 62, 10.5, 0, Math.PI * 2);
        ctx.fill();

        this._rafId = requestAnimationFrame(draw);
      };
      this._rafId = requestAnimationFrame(draw);
    }
  }

  // 3. Live2D 适配器：支持导入自定义 model3.json；未配置时优雅回退内置 SVG
  class Live2DAvatarAdapter extends AvatarAdapter {
    constructor(svgFallback, modelUrl = "", onStatus = null) {
      super("live2d");
      this.svgFallback = svgFallback;
      this.modelUrl = (modelUrl || "").trim();
      this.onStatus = onStatus;
      this._mounted = false;
    }

    mount(container) {
      this._mounted = true;
      if (!this.modelUrl) {
        this.svgFallback.mount(container);
        if (this.onStatus) {
          this.onStatus("Live2D 未配置 model3.json URL，当前使用 SVG 形象占位");
        }
        return;
      }
      this.svgFallback.mount(container);
      if (this.onStatus) {
        this.onStatus("已登记 Live2D 模型地址（需本地 Cubism Core 运行时），当前以 SVG 兼容呈现");
      }
    }

    unmount() {
      this._mounted = false;
      this.svgFallback.unmount();
    }

    setEmotion(emotion) {
      super.setEmotion(emotion);
      this.svgFallback.setEmotion(emotion);
    }

    setMouthOpen(level) {
      super.setMouthOpen(level);
      this.svgFallback.setMouthOpen(level);
    }

    lookAt(nx, ny) {
      super.lookAt(nx, ny);
      this.svgFallback.lookAt(nx, ny);
    }

    playAction(action) {
      super.playAction(action);
      this.svgFallback.playAction(action);
    }
  }

  class DoraemonAvatarManager {
    constructor({ container, svgEl, stageEl, onStatus }) {
      this.container = container;
      this.svgEl = svgEl;
      this.stageEl = stageEl;
      this.onStatus = onStatus || (() => {});
      this.current = null;
      this.mode = "svg";
      this.modelUrl = "";
      this.setMode("svg", "");
    }

    setMode(mode, modelUrl = "") {
      const normalized = ["svg", "3d", "live2d"].includes(mode) ? mode : "svg";
      if (this.current && this.mode === normalized && this.modelUrl === (modelUrl || "")) {
        return;
      }
      const prevEmotion = this.current ? this.current.emotion : "neutral";
      if (this.current) this.current.unmount();

      this.mode = normalized;
      this.modelUrl = (modelUrl || "").trim();

      if (normalized === "3d") {
        this.current = new ThreeDProceduralAvatarAdapter(
          this.stageEl,
          this.modelUrl,
          this.onStatus
        );
        this.onStatus("3D 模式加载中…");
      } else if (normalized === "live2d") {
        const svgSub = new SvgAvatarAdapter(this.svgEl, this.stageEl);
        this.current = new Live2DAvatarAdapter(svgSub, this.modelUrl, this.onStatus);
      } else {
        this.current = new SvgAvatarAdapter(this.svgEl, this.stageEl);
        this.onStatus("SVG 轻量形象");
      }

      this.current.mount(this.container);
      this.current.setEmotion(prevEmotion);
    }

    setEmotion(emotion) {
      if (this.current) this.current.setEmotion(emotion);
    }

    setMouthOpen(level) {
      if (this.current) this.current.setMouthOpen(level);
    }

    lookAt(nx, ny) {
      if (this.current) this.current.lookAt(nx, ny);
    }

    playAction(action) {
      if (this.current) this.current.playAction(action);
    }
  }

  window.AvatarAdapter = AvatarAdapter;
  window.DoraemonAvatarManager = DoraemonAvatarManager;
})();
