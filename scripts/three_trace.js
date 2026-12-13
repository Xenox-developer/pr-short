// Runs in the offline renderer before the generated module is loaded.
// Never use UUIDs: Three.js assigns new ones on every load.
function monitor(renderer, THREE, cameraOnly, passes, blocking) {
  const encode = new TextEncoder();
  const sha = async value => {
    const bytes = await crypto.subtle.digest('SHA-256', encode.encode(JSON.stringify(value)));
    return Array.from(new Uint8Array(bytes), x => x.toString(16).padStart(2, '0')).join('');
  };
  const geometry = new WeakMap();
  function buffer(attribute) {
    if (!attribute) return null;
    const attr = attribute.data || attribute;
    const cache = geometry.get(attr);
    if (cache && cache.version === attr.version && cache.array === attr.array) return cache.hash;
    if (!attr.array) throw Error('Cannot observe geometry without a CPU buffer');
    const data = new Uint8Array(attr.array.buffer, attr.array.byteOffset, attr.array.byteLength);
    let hash = 2166136261;
    for (let i=0; i<data.length; ++i) hash = Math.imul(hash ^ data[i], 16777619);
    geometry.set(attr, {version:attr.version, array:attr.array, hash});
    return hash;
  }
  const frustum = new THREE.Frustum(), vp = new THREE.Matrix4();
  const point = new THREE.Vector3(), rotation = new THREE.Quaternion(), scale = new THREE.Vector3();
  let views, world, surroundings, actors, drawn, primary, pose, subjects, depths;
  let check, extra, keep, roots;
  const reset = (query, retained=[]) => {
    check=query; extra={}; keep=retained;
    views = []; world = []; surroundings = []; actors = new Map(); drawn = false; primary = null;
  };
  reset();
  // An intersecting bounding sphere is a candidate for visibility. Occlusion and the
  // readability of the action must still be checked in the rendered image.
  function probe(o, key, camera, visible) {
    if (!subjects.has(key)) subjects.set(key, 'hidden');
    if (!visible || subjects.get(key) === 'in_view' || !o.geometry || !camera.layers.test(o.layers)) return;
    const materials = Array.isArray(o.material) ? o.material : [o.material];
    if (!materials.some(m => m?.visible && (!m.transparent || m.opacity > 0))) return;
    subjects.set(key, frustum.intersectsObject(o) ? 'in_view' : 'outside');
  }
  function visit(o, actor, shown, camera, prop) {
    const id = o.userData?.actorId;
    if (id !== undefined) {
      if (typeof id !== 'string' || !id || actor !== null)
        throw Error('Actor roots must have nonempty, nonnested IDs');
      if (!actors.has(id)) actors.set(id, []);
      actor = id;
    }
    const visible = shown && o.visible;
    if (camera) {
      prop = o.userData?.propId ?? prop;
      if (id) {
        o.matrixWorld.decompose(point,rotation,scale);
        const root = [...point.toArray(),...rotation.normalize().toArray()];
        if (root.every(Number.isFinite)) roots.set(id,root);
      }
      if (id || o.userData?.propId) {
        const depth = -point.setFromMatrixPosition(o.matrixWorld).applyMatrix4(camera.matrixWorldInverse).z;
        if (visible && depth > 0) depths.push(depth);
      }
      if (actor) probe(o, actor, camera, visible);
      if (prop) probe(o, prop, camera, visible);
    }
    if (!cameraOnly && (id || o.geometry || o.isLight || o.isBone)) {
      const row = [o.type,visible,o.matrixWorld.toArray(),o.morphTargetInfluences?.slice(),
                   buffer(o.geometry?.attributes?.position),buffer(o.instanceMatrix),o.count,
                   o.intensity,o.color?.getHex(),o.material?.color?.getHex(),o.material?.opacity];
      world.push(row);
      if (actor !== null) actors.get(actor).push(row);
      else surroundings.push(row);
    }
    if (!o.isCamera) for (const child of o.children) visit(child,actor,visible,camera,prop);
  }
  const render = renderer.render.bind(renderer);
  renderer.render = (scene, camera) => {
    if (blocking && !renderer.getRenderTarget()) passes.blocking(scene,camera,keep);
    else render(scene, camera);
    const view = camera.matrixWorld.elements.concat(camera.projectionMatrix.elements);
    if (!view.every(Number.isFinite)) throw Error('Non-finite camera');
    if (!renderer.getRenderTarget()) drawn = true;
    const measure = !views.length || (camera.isPerspectiveCamera && !primary);
    if (camera.isPerspectiveCamera && !primary) primary = view;
    views.push(view);
    if (measure) {
      roots = new Map();
      subjects = new Map();
      depths = [];
      frustum.setFromProjectionMatrix(vp.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse));
      camera.matrixWorld.decompose(point,rotation,scale);
      pose = [...point.toArray(),...rotation.normalize().toArray(),Math.abs(camera.projectionMatrix.elements[5])];
    }
    visit(scene,null,true,measure ? camera : null,null);
    if (measure) {
      if (check) extra=passes.evidence(scene,camera,check);
      depths.sort((a,b) => a-b);
      const depth = depths[Math.floor(depths.length/2)] ?? Math.abs(camera.matrixWorldInverse.elements[14]);
      pose.push(camera.isOrthographicCamera ? 1 : depth);
      if (!pose.every(Number.isFinite) || pose[7] <= 0) throw Error('Invalid camera projection or transform');
    }
  };
  async function snapshot() {
    if (!drawn) throw Error('No render to the output canvas');
    extra.roots = Object.fromEntries(roots);
    if (cameraOnly) return {...extra,pose,subjects:Object.fromEntries(subjects)};
    const [camera, main, transforms, rest, pairs] = await Promise.all([
      sha(views), sha(primary || views[0]), sha(world), sha(surroundings),
      Promise.all([...actors].map(async ([id,rows]) => [id,await sha(rows)]))
    ]);
    return {...extra,camera,main,world:transforms,surroundings:rest,actors:Object.fromEntries(pairs),
            pose,subjects:Object.fromEntries(subjects)};
  }
  return {reset,snapshot};
}
