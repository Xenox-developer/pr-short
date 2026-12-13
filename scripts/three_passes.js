// Extra passes are private to the offline browser. They never enter the scene module.
export function passes(T, renderer, draw) {
  const size = renderer.getDrawingBufferSize(new T.Vector2());
  const width = Math.min(480, size.x), height = Math.max(1, Math.round(width * size.y / size.x));
  const mask = new T.WebGLRenderTarget(width, height);
  const buffer = new Uint8Array(width * height * 4);
  const area = (size.x * size.y) / (width * height);
  const black = new T.Color(0);
  const paint = c => new T.MeshBasicMaterial({color:c, fog:false, toneMapped:false, side:T.DoubleSide});
  const dark = paint(0), light = paint(0xffffff);
  const empty = paint(0);
  empty.visible = false;
  const boxes = new Map();

  function count(scene,camera) {
    renderer.clear();
    draw(scene,camera);
    renderer.readRenderTargetPixels(mask,0,0,width,height,buffer);
    let n=0;
    for (let i=0;i<buffer.length;i+=4) if (buffer[i]>127) n++;
    return Math.round(n*area);
  }
  function evidence(scene,camera,check) {
    const areas = new Map(), anchors = new Map(), nodes = new Map(), meshes = [];
    const need = new Set(check.parts);
    scene.traverse(o => {
      const d = o.userData;
      for(const key of [d.actorId,d.propId,d.partId]) if (need.has(key))
        nodes.set(key,nodes.has(key) ? null : o);
      const id=d.anchorId;
      if(check.anchors.includes(id)) {
        const p = new T.Vector3().setFromMatrixPosition(o.matrixWorld).toArray();
        if (!p.every(Number.isFinite)) throw Error('Invalid interaction point');
        anchors.set(id,anchors.has(id)?null:p);
      }
      if(o.material) meshes.push([o,o.material]);
    });
    if (nodes.size) {
      const target = renderer.getRenderTarget(), bg = scene.background, override = scene.overrideMaterial;
      const shadow = renderer.shadowMap.enabled, old = renderer.getClearColor(new T.Color()), alpha=renderer.getClearAlpha();
      try {
        renderer.shadowMap.enabled = false;
        scene.background = null;
        scene.overrideMaterial = null;
        renderer.setRenderTarget(mask);
        renderer.setClearColor(black,1);
        for (const [id,node] of nodes) {
          if (!node) continue;
          const members = new Set();
          node.traverse(o=>members.add(o));
          if (![...members].some(o=>o.isMesh)) continue;
          // Object masks measure solid geometry. Transparent occluders, sprites and
          // shader cutouts require confirmation on the normal render.
          for(const [o,m] of meshes) {
            const color = mat => {
              if(!o.isMesh || !mat.visible || (mat.transparent && mat.opacity<=0)) return empty;
              return members.has(o) ? light : mat.transparent && mat.opacity<1 ? empty : dark;
            };
            o.material = Array.isArray(m) ? m.map(color) : color(m);
          }
          const visible = count(scene,camera);
          for(const [o] of meshes) if(!members.has(o)) o.material = empty;
          const projected = count(scene,camera);
          areas.set(id,[visible,Math.max(visible,projected)]);
        }
      } finally {
        for(const [o,m] of meshes) o.material=m;
        scene.background=bg;
        scene.overrideMaterial=override;
        renderer.shadowMap.enabled=shadow;
        renderer.setRenderTarget(target);
        renderer.setClearColor(old,alpha);
      }
    }
    return {areas:Object.fromEntries(areas),anchors:Object.fromEntries(anchors)};
  }

  function blocking(scene,camera,keep) {
    const roots=[];
    scene.traverse(o=>{ if(o.userData.actorId) roots.push(o); });
    if (!roots.length) throw Error('Blocking needs tagged actor roots');
    scene.updateMatrixWorld(true);
    const hidden=[], added=[];
    try {
      for (const root of roots) {
        const id=root.userData.actorId;
        if (!boxes.has(id)) {
          const base = paint(new T.Color().setHSL((boxes.size*.618+.61)%1,.45,.43));
          const box=new T.Mesh(new T.BoxGeometry(), [base,base,base,base,paint(0x43db70),paint(0xe44f42)]);
          const forward=new T.Vector3().fromArray(root.userData.forward || [0,0,1]).normalize();
          if (!forward.length()) throw Error('Invalid actor forward axis');
          box.quaternion.setFromUnitVectors(new T.Vector3(0,0,1),forward);
          boxes.set(id,box);
        }
        const proxy=boxes.get(id);
        const inverse=new T.Matrix4().makeRotationFromQuaternion(proxy.quaternion.clone().invert())
          .multiply(root.matrixWorld.clone().invert());
        const m=new T.Matrix4(), bounds=new T.Box3(), center=new T.Vector3(), size=new T.Vector3();
        const mean=new T.Vector3(), second=new T.Vector3();
        let mass=0;
        // Fit a stable core in actor space. A union of extremities (especially
        // limbs, tails or antennae) can put the camera inside a huge box.
        function collect(o) {
          if (!o.visible || o.userData.propId) return;
          if(o.isMesh && (Array.isArray(o.material) || o.material.visible)) {
            if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
            m.multiplyMatrices(inverse,o.matrixWorld);
            o.geometry.boundingBox.getSize(size);
            const weight=Math.abs(size.x*size.y*size.z*m.determinant());
            if (weight>0) {
              bounds.copy(o.geometry.boundingBox).applyMatrix4(m);
              bounds.getCenter(center);
              bounds.getSize(size);
              mean.addScaledVector(center,weight);
              second.addScaledVector(center.multiply(center),weight);
              second.addScaledVector(size.multiply(size),weight/12);
              mass+=weight;
            }
            if (!keep.includes(id)) {
              hidden.push([o,o.layers.mask]);
              o.layers.mask=0;
            }
          }
          for(const child of o.children) collect(child);
        }
        const previous = hidden.length;
        collect(root);
        if (!mass) {
          if (hidden.length > previous)
            throw Error('Cannot estimate volume for actor '+id);
          continue;
        }
        mean.divideScalar(mass);
        proxy.position.copy(mean).applyQuaternion(proxy.quaternion);
        if (!proxy.userData.sized) {
          const variance=second.divideScalar(mass).sub(mean.multiply(mean));
          proxy.scale.set(...variance.toArray().map(v=>2.8*Math.sqrt(Math.max(v,1e-10))));
          if (root.userData.proxySize) proxy.scale.fromArray(root.userData.proxySize);
          if (!proxy.scale.toArray().every(n=>Number.isFinite(n) && n>0)) throw Error('Invalid proxy size');
          proxy.userData.sized=true;
        }
        if (keep.includes(id)) continue;
        root.add(proxy);
        added.push(proxy);
      }
      draw(scene,camera);
    } finally {
      for (const [o,layers] of hidden) o.layers.mask=layers;
      for (const o of added) o.removeFromParent();
    }
  }
  return {evidence,blocking};
}
