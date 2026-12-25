/* hb-nd.js: the yoga room in 3D (window.HBN), on top of the New Dawn stage (nd-stage.js -> ND.stage).
   HBN.room(el, json, onPick)  draws or updates one room. json = {rows, cols, blocked: ["A1"], taken: ["B2"], mine, selected,
     loose: people booked without choosing a mat (drawn as rolled mats by the wall), accent: "sage", pick: bool, label: "..."}
   Same names as HBD.matGrid: rows are letters from the teacher backwards, columns are numbers from the left.
   The same call again only moves what changed (someone sits down, a mat is chosen). Without WebGL the SVG version stays.
   Every mat is also a real button in the flat plan (Components/MatGrid) or a normal booking button beside the scene. */
(function () {
  'use strict';
  var HBN = window.HBN = {}, PX = 1.08, PZ = 2.02, DIR = [0.5, 0.86, 0.98], live = [];
  var TOPS = ['#6f8fa0', '#b86f52', '#7c8f63', '#8a6c8f', '#c79a4b', '#5d7c74', '#a65d63', '#d8cbb4'], PANTS = ['#3f4a4a', '#4d4358', '#584a3e', '#36485a', '#5b5b52'];
  var SKIN = ['#f0cdb0', '#dba883', '#b97f5a', '#8d5a3c', '#5e3b29'], HAIR = ['#2a211d', '#5a3a26', '#8a5a34', '#b98a4e', '#3b3b40', '#a8a29a'];
  var MATS = ['#7f9c84', '#8fa7b5', '#b98d7a', '#9c86a3', '#c2a76c', '#6f8d88'];
  var ACC = { sage: '#4f6d53', clay: '#a8573a', lake: '#3f6d83', plum: '#7a5074', sun: '#96701f', moss: '#5f6b2f' };
  function name(r, c) { return String.fromCharCode(65 + r) + (c + 1); }
  function dims(d) { return { W: d.cols * PX + 1.5, D: d.rows * PZ + 2.15 }; }
  function spot(d, r, c) { return [(c - (d.cols - 1) / 2) * PX + 0.22, -d.rows * PZ / 2 + 0.98 + r * PZ + 0.24]; }
  function hash(s) { var h = 7; for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return (h * 2654435761) >>> 0; }
  function pick(list, h, salt) { return list[((h ^ (salt * 2654435)) * 48271 >>> (salt * 3)) % list.length]; }
  function dark(el) { var c = document.createElement('canvas').getContext('2d'); c.fillStyle = '#fff'; c.fillStyle = getComputedStyle(el.isConnected ? el : document.documentElement).getPropertyValue('--c-bg').trim() || '#fff'; c.fillRect(0, 0, 1, 1); var p = c.getImageData(0, 0, 1, 1).data; return p[0] + p[1] + p[2] < 300; }
  function all(d) {
    var out = [];
    for (var r = 0; r < d.rows; r++) for (var c = 0; c < d.cols; c++) {
      var id = name(r, c), p = spot(d, r, c);
      out.push({ id: id, x: p[0], z: p[1], blocked: d.blocked.indexOf(id) >= 0, h: hash(id + d.rows) });
    }
    return out;
  }
  function state(d, id) { return id === d.mine ? 'mine' : d.taken.indexOf(id) >= 0 ? 'taken' : id === d.selected ? 'sel' : ''; }

  /* ---------------------------------------------------------------- the still version: the same room as SVG */
  function still(el, d, night) {
    var n = Math.hypot(DIR[0], DIR[1], DIR[2]), v = [DIR[0] / n, DIR[1] / n, DIR[2] / n], rl = Math.hypot(v[2], v[0]);
    var R = [v[2] / rl, 0, -v[0] / rl], U = [v[1] * R[2], v[2] * R[0] - v[0] * R[2], -v[1] * R[0]];
    function P(x, y, z) { return [(x * R[0] + z * R[2]) * 100, -(x * U[0] + y * U[1] + z * U[2]) * 100]; }
    function poly(pts, fill) { return '<polygon points="' + pts.map(function (p) { return P(p[0], p[1], p[2]).map(Math.round).join(','); }).join(' ') + '" fill="' + fill + '"/>'; }
    var s = dims(d), w = s.W / 2, h = s.D / 2, H = 2.2, acc = ACC[d.accent] || ACC.sage;
    var o = poly([[-w, 0, -h], [w, 0, -h], [w, H, -h], [-w, H, -h]], night ? '#3b4039' : '#efe6d6') + poly([[-w, 0, h], [-w, 0, -h], [-w, H, -h], [-w, H, h]], night ? '#2f342e' : '#e3d7c3') +
      poly([[-w, 0, -h], [w, 0, -h], [w, 0, h], [-w, 0, h]], night ? '#5d4a37' : '#d2ab80');
    [-0.25, 0.25].forEach(function (k) { o += poly([[s.W * k - .6, .5, -h], [s.W * k + .6, .5, -h], [s.W * k + .6, 1.8, -h], [s.W * k - .6, 1.8, -h]], night ? '#28384a' : '#cfe3e6'); });
    all(d).forEach(function (m) {
      if (m.blocked) return;
      var st = state(d, m.id), c = st === 'mine' ? acc : st === 'sel' ? '#c8714e' : st ? pick(MATS, m.h, 2) : night ? '#cfc6b4' : '#fbf5ea';
      o += poly([[m.x - .33, .02, m.z - .86], [m.x + .33, .02, m.z - .86], [m.x + .33, .02, m.z + .86], [m.x - .33, .02, m.z + .86]], c);
      if (st) {
        var a = P(m.x, .3, m.z), b = P(m.x, .72, m.z), top = st === 'mine' ? acc : st === 'sel' ? '#a8573a' : pick(TOPS, m.h, 1);
        o += '<ellipse cx="' + a[0] + '" cy="' + (a[1] + 14) + '" rx="34" ry="13" fill="' + pick(PANTS, m.h, 3) + '"/><ellipse cx="' + a[0] + '" cy="' + a[1] + '" rx="18" ry="27" fill="' + top + '"/><circle cx="' + b[0] + '" cy="' + b[1] + '" r="13" fill="' + pick(HAIR, m.h, 4) + '"/>';
      }
    });
    var c1 = P(-w, 0, h)[0], c2 = P(w, 0, -h)[0], y1 = P(-w, H, -h)[1], y2 = P(w, 0, h)[1];
    var host = el.querySelector('.nd-still');
    if (!host) { host = document.createElement('div'); host.className = 'nd-still'; el.appendChild(host); }
    host.innerHTML = '<svg aria-hidden="true" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" viewBox="' + [c1 - 30, y1 - 30, c2 - c1 + 60, y2 - y1 + 60].map(Math.round).join(' ') + '">' + o + '</svg>';
  }

  /* ---------------------------------------------------------------- geometry helpers */
  function merge(T, list) {
    var pos = [], nor = [];
    list.forEach(function (g) {
      var n = g.index ? g.toNonIndexed() : g, a = n.attributes.position.array, b = n.attributes.normal.array;
      for (var i = 0; i < a.length; i++) { pos.push(a[i]); nor.push(b[i]); }
      if (n !== g) n.dispose(); g.dispose();
    });
    var out = new T.BufferGeometry();
    out.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); out.setAttribute('normal', new T.Float32BufferAttribute(nor, 3));
    return out;
  }
  function limb(T, a, b, r) {
    var A = new T.Vector3(a[0], a[1], a[2]), B = new T.Vector3(b[0], b[1], b[2]), d = B.clone().sub(A), g = new T.CapsuleGeometry(r, d.length(), 4, 10);
    g.applyQuaternion(new T.Quaternion().setFromUnitVectors(new T.Vector3(0, 1, 0), d.clone().normalize())); var m = A.add(B).multiplyScalar(.5); g.translate(m.x, m.y, m.z); return g;
  }
  function ball(T, r, p, s) { var g = new T.SphereGeometry(r, 18, 14); if (s) g.scale(s[0], s[1], s[2]); g.translate(p[0], p[1], p[2]); return g; }
  function slab(T, w, d, h, r) {
    var s = new T.Shape(), x = w / 2, y = d / 2; r = Math.min(r, x, y);
    s.moveTo(-x + r, -y); s.lineTo(x - r, -y); s.quadraticCurveTo(x, -y, x, -y + r); s.lineTo(x, y - r); s.quadraticCurveTo(x, y, x - r, y); s.lineTo(-x + r, y); s.quadraticCurveTo(-x, y, -x, y - r); s.lineTo(-x, -y + r); s.quadraticCurveTo(-x, -y, -x + r, -y);
    var g = new T.ExtrudeGeometry(s, { depth: h, bevelEnabled: true, bevelSize: .012, bevelThickness: .008, bevelSegments: 2, curveSegments: 5 }); g.rotateX(-Math.PI / 2); return g;
  }
  /* Someone sitting cross-legged, facing the teacher (-z), about 0.9 high, in parts by colour. */
  function person(T) {
    var torso = new T.LatheGeometry([[.001, .06], [.17, .08], [.155, .2], [.125, .31], [.15, .43], [.165, .51], [.13, .575], [.055, .61], [.001, .62]].map(function (p) { return new T.Vector2(p[0], p[1]); }), 20);
    torso.scale(1, 1, .72); torso.translate(0, 0, .04);
    var L = function (s) { return [limb(T, [.09 * s, .11, .03], [.33 * s, .11, -.2], .082), limb(T, [.33 * s, .1, -.2], [-.05 * s, .07, -.31], .064)]; };
    var A = function (s) { return [limb(T, [.25 * s, .33, .02], [.3 * s, .19, -.17], .036), ball(T, .045, [.3 * s, .175, -.2], [1, .7, 1.2]), ball(T, .055, [-.09 * s, .055, -.33], [1.5, .7, .9])]; };
    return {
      legs: merge(T, L(1).concat(L(-1), [ball(T, .19, [0, .12, .05], [1, .62, .85])])),
      top: merge(T, [torso, limb(T, [.155, .52, .04], [.25, .34, .025], .05), limb(T, [-.155, .52, .04], [-.25, .34, .025], .05)]),
      skin: merge(T, A(1).concat(A(-1), [limb(T, [0, .58, .035], [0, .66, .02], .046), ball(T, .108, [0, .765, 0], [.92, 1.14, 1])])),
      bun: merge(T, [ball(T, .117, [0, .79, .018], [.98, 1.05, 1]), ball(T, .055, [0, .93, .045])]),
      long: merge(T, [ball(T, .117, [0, .79, .018], [.98, 1.05, 1]), limb(T, [0, .76, .085], [0, .55, .15], .058)]),
      short: merge(T, [ball(T, .115, [0, .797, .02], [1, 1, .98])])
    };
  }
  function plant(T, scale, seed) {
    var g = [], i;
    for (i = 0; i < 11; i++) {
      var a = i * 2.4 + seed, t = .35 + (i % 4) * .16, l = new T.SphereGeometry(.2, 10, 8); l.scale(.34, 1.25, .09); l.translate(0, .24, 0); l.rotateX(t); l.rotateY(a); l.translate(0, .36 + (i % 3) * .1, 0); g.push(l);
    }
    var m = merge(T, g); m.scale(scale, scale, scale); return m;
  }
  function paint(w, h, f) { var c = document.createElement('canvas'); c.width = w; c.height = h; f(c.getContext('2d'), w, h); return c; }

  function build(ctx, box) {
    var T = ctx.THREE, sc = ctx.scene, d = box.d, night = box.night, s = dims(d), w = s.W / 2, h = s.D / 2, H = 2.25, acc = ACC[d.accent] || ACC.sage;
    var mats = all(d), dummy = new T.Object3D(), col = new T.Color(), R = ctx.renderer;
    R.shadowMap.enabled = true; R.shadowMap.type = T.PCFSoftShadowMap;
    function M(c, o) { return new T.MeshStandardMaterial(Object.assign({ color: c, roughness: .86, metalness: 0 }, o || {})); }
    function add(g, m, x, y, z, cast) { var o = new T.Mesh(g, m); o.position.set(x || 0, y || 0, z || 0); o.castShadow = cast !== false; o.receiveShadow = true; sc.add(o); return o; }
    function tex(c) { var t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 4; return t; }

    /* light: morning sun through the windows, or a lantern-lit evening in dark mode */
    sc.add(new T.HemisphereLight(night ? '#8fa0b8' : '#fff8ea', night ? '#4a3626' : '#c49a70', night ? 1.5 : 1.6));
    var sun = new T.DirectionalLight(night ? '#ffcf96' : '#ffe6bd', night ? 1.7 : 2.1), far = Math.max(w, h) + 1.5;
    sun.position.set(-far * .5, far * 1.15, -far * .85); sun.castShadow = true; sun.shadow.mapSize.set(ctx.small ? 1024 : 2048, ctx.small ? 1024 : 2048); sun.shadow.radius = 5; sun.shadow.bias = -.0006; sun.shadow.normalBias = .02;
    var sh = sun.shadow.camera; sh.left = sh.bottom = -far * 1.25; sh.right = sh.top = far * 1.25; sh.near = .1; sh.far = far * 5; sc.add(sun);
    var fill = new T.DirectionalLight(night ? '#9db4d8' : '#dfeaf2', night ? .6 : .65); fill.position.set(6, 5, 8); sc.add(fill);

    /* the floor: planks, and each mat's name at its foot */
    var K = Math.min(150, 2000 / Math.max(s.W, s.D)), FW = Math.round(s.W * K), FD = Math.round(s.D * K), g = paint(FW, FD, function (c) {
      var pw = .34 * K, i, y;
      for (i = 0; i * pw < FW; i++) for (y = -((i * 137) % 100) / 100 * 2.4 * K; y < FD; y += 2.4 * K) {
        var k = hash(i + '.' + Math.round(y)) % 100 / 100; c.fillStyle = night ? 'hsl(28,' + (26 + k * 6) + '%,' + (27 + k * 5) + '%)' : 'hsl(31,' + (42 + k * 10) + '%,' + (65 + k * 7) + '%)'; c.fillRect(i * pw, y, pw - 1, 2.4 * K - 1);
      }
      c.fillStyle = night ? '#e9dfcf' : '#4a3a2a'; c.font = '600 ' + Math.round(.17 * K) + 'px "DM Sans",sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle';
      mats.forEach(function (m) { if (!m.blocked) c.fillText(m.id, (m.x + w) * K, (m.z + .985 + h) * K); });
    });
    var floor = add(new T.PlaneGeometry(s.W, s.D), M('#ffffff', { map: tex(g), roughness: .62 }), 0, .001, 0, false); floor.rotation.x = -Math.PI / 2;
    add(slab(T, s.W + .24, s.D + .24, .16, .12), M(night ? '#4a3c2e' : '#a67e56'), 0, -.19, 0, false);

    /* two walls, two arched windows with the river outside */
    var wallM = M(night ? '#565c52' : '#f7f0e4', { emissive: night ? '#000000' : '#6b6355', emissiveIntensity: .5 }), shape = new T.Shape(), arch = [], n = s.W > 6.4 ? 3 : 2, aw = .52;
    shape.moveTo(-w - .12, 0); shape.lineTo(w, 0); shape.lineTo(w, H); shape.lineTo(-w - .12, H); shape.closePath();
    for (var i = 0; i < n; i++) {
      var ax = -w + s.W * (i + .5) / n, p = new T.Path(); p.moveTo(ax - aw, .42); p.lineTo(ax + aw, .42); p.lineTo(ax + aw, 1.35); p.absarc(ax, 1.35, aw, 0, Math.PI, false); p.lineTo(ax - aw, .42); shape.holes.push(p); arch.push(ax);
    }
    add(new T.ExtrudeGeometry(shape, { depth: .12, bevelEnabled: false, curveSegments: 20 }), wallM, 0, 0, -h - .12);
    add(new T.BoxGeometry(.12, H, s.D), wallM, -w - .06, H / 2, 0, false);
    var view = add(new T.PlaneGeometry(s.W, 2), new T.MeshBasicMaterial({ map: tex(paint(512, 160, function (c, a, b) {
      var y = c.createLinearGradient(0, 0, 0, b); y.addColorStop(0, night ? '#1d2b45' : '#a9d0de'); y.addColorStop(1, night ? '#6b5a6e' : '#fbeed3'); c.fillStyle = y; c.fillRect(0, 0, a, b);
      c.fillStyle = night ? '#1a2620' : '#8fae92'; c.beginPath(); c.moveTo(0, b * .72); c.bezierCurveTo(a * .2, b * .42, a * .42, b * .4, a * .6, b * .66); c.bezierCurveTo(a * .74, b * .5, a * .9, b * .56, a, b * .68); c.lineTo(a, b); c.lineTo(0, b); c.fill();
      c.fillStyle = night ? '#33486b' : '#c9e0e2'; c.fillRect(0, b * .8, a, b * .2);
    })) }), 0, 1.15, -h - .3, false); view.receiveShadow = false;
    arch.forEach(function (ax) { add(merge(T, [new T.BoxGeometry(.035, 1.42, .05).translate(ax, 1.13, -h - .06), new T.BoxGeometry(1.04, .035, .05).translate(ax, 1.12, -h - .06), new T.BoxGeometry(1.2, .05, .22).translate(ax, .4, -h - .02)]), M(night ? '#8a7a64' : '#c9a67c')); });

    /* the shelf, bolsters, a plant: things a studio has. Rolled mats stand for people who haven't picked a mat. */
    var roll = new T.CylinderGeometry(.085, .085, .66, 16), loose = Math.min(d.loose || 0, Math.floor(s.D / .27) - 8), LX = -w + .16;
    for (i = 0; i < loose; i++) { var q = add(i ? roll.clone() : roll, M(pick(MATS, hash('r' + i), 2)), LX, .34, h - .35 - i * .27); q.rotation.z = -.12; }
    add(new T.BoxGeometry(.3, .05, 1.5), M(night ? '#7b6248' : '#b98d63'), -w + .17, 1.22, -h + 1.5);
    var bol = ['#a8573a', '#7f9c84', '#d8cbb4'].map(function (c, k) { var b = add(new T.CapsuleGeometry(.11, .26, 6, 14), M(c), -w + .18, 1.37, -h + 1.03 + k * .46); b.rotation.x = Math.PI / 2; return b; }), leaf = M(night ? '#5d7d5e' : '#6d9468', { side: T.DoubleSide }), pot = M('#b8674a');
    function potted(x, z, k, seed) { add(new T.CylinderGeometry(.17 * k, .12 * k, .3 * k, 20), pot, x, .15 * k, z); add(plant(T, k, seed), leaf, x, 0, z); }
    potted(w - .34, -h + .36, 1.35, 1); mats.forEach(function (m) { if (m.blocked) potted(m.x, m.z, 1.15, m.h % 7); });

    /* the teacher on a round rug, with a bowl and two candles */
    var P = person(T), tz = -h + .92;
    add(new T.CylinderGeometry(.62, .62, .025, 40), M(new T.Color(acc).lerp(new T.Color('#ffffff'), night ? .15 : .35)), .22, .014, tz, false);
    [['legs', '#efe6d6'], ['top', acc], ['skin', '#c98f69'], ['bun', '#3a2a22']].forEach(function (x) { var o = add(P[x[0]].clone(), M(x[1], { roughness: .8 }), .22, .03, tz + .04); o.rotation.y = Math.PI; o.scale.setScalar(1.1); });
    add(new T.LatheGeometry([[.001, 0], [.07, .005], [.12, .07], [.125, .11], [.11, .105], [.06, .03], [.001, .025]].map(function (a) { return new T.Vector2(a[0], a[1]); }), 24), M('#c49a45', { metalness: .65, roughness: .35 }), 1.02, .01, tz + .15);
    var flames = [1.28, -.72].map(function (x) { add(new T.CylinderGeometry(.045, .05, .13, 16), M('#fbf3e2'), x, .065, tz + .05); var f = add(new T.SphereGeometry(.026, 10, 10), new T.MeshBasicMaterial({ color: '#ffc35c' }), x, .175, tz + .05, false); f.scale.y = 1.9; return f; });
    if (night) { var lamp = new T.PointLight('#ffb566', 9, 9, 1.8); lamp.position.set(.2, 1.9, tz + .7); sc.add(lamp); add(new T.SphereGeometry(.2, 20, 16).scale(1, .8, 1), new T.MeshBasicMaterial({ color: '#ffdca6' }), .2, 2.1, tz + .3, false); }

    /* the mats and the people on them, instanced: a hundred students cost the same few draws as ten */
    var N = mats.length, matMesh = new T.InstancedMesh(slab(T, .66, 1.72, .022, .05), M('#ffffff', { roughness: .92 }), N), parts = {};
    matMesh.receiveShadow = true; matMesh.castShadow = true; matMesh.frustumCulled = false; sc.add(matMesh); ctx.pickables.push(matMesh);
    ['legs', 'top', 'skin', 'bun', 'long', 'short'].forEach(function (k) { var o = parts[k] = new T.InstancedMesh(P[k], M('#ffffff', { roughness: .8 }), N); o.castShadow = o.receiveShadow = true; o.frustumCulled = false; sc.add(o); });
    var ring = new T.Mesh(new T.RingGeometry(1, 1.035, 48), new T.MeshBasicMaterial({ color: '#c8714e', transparent: true })); ring.rotation.x = -Math.PI / 2; ring.visible = false; sc.add(ring);
    var hover = -1, tip = document.createElement('div'); tip.className = 'hbn-tip'; tip.hidden = true; ctx.el.appendChild(tip);
    mats.forEach(function (m, k) { m.p = 0; m.y = 0; m.wait = ctx.still ? 0 : .15 + (m.h % 100) / 100 * 1.3; m.st = null; });

    function dress() {
      mats.forEach(function (m, k) {
        var st = m.blocked ? '' : state(box.d, m.id), was = m.st; m.st = st;
        if (was !== null && st && !was) m.wait = 0;
        if (st) m.look = st;
        var me = m.look === 'mine' || m.look === 'sel', mc = st === 'mine' ? acc : st === 'sel' ? '#c8714e' : st ? pick(MATS, m.h, 2) : night ? '#cfc6b4' : '#e6dccb';
        matMesh.setColorAt(k, col.set(mc));
        parts.legs.setColorAt(k, col.set(pick(PANTS, m.h, 3))); parts.top.setColorAt(k, col.set(me ? (m.look === 'mine' ? acc : '#c8714e') : pick(TOPS, m.h, 1)));
        parts.skin.setColorAt(k, col.set(pick(SKIN, m.h, 2)));
        ['bun', 'long', 'short'].forEach(function (x) { parts[x].setColorAt(k, col.set(pick(HAIR, m.h, 4))); });
      });
      [matMesh].concat(Object.keys(parts).map(function (k) { return parts[k]; })).forEach(function (o) { o.instanceColor.needsUpdate = true; });
      var on = mats.filter(function (m) { return m.st === 'mine' || m.st === 'sel'; })[0];
      ring.visible = !!on; if (on) { ring.position.set(on.x, .03, on.z); ring.material.color.set(on.st === 'mine' ? acc : '#c8714e'); }
    }
    function frame(t, dt) {
      var calm = ctx.still;
      mats.forEach(function (m, k) {
        m.wait -= dt;
        var to = m.st && m.wait <= 0 ? 1 : 0; m.p = calm ? (m.st ? 1 : 0) : m.p + (to - m.p) * (1 - Math.exp(-dt * 7)); if (Math.abs(to - m.p) < .002) m.p = to;
        m.y += ((hover === k ? .07 : 0) - m.y) * (calm ? 1 : 1 - Math.exp(-dt * 14));
        dummy.position.set(m.x, m.blocked ? 0 : .012 + m.y, m.z); dummy.rotation.set(0, 0, 0); dummy.scale.setScalar(m.blocked ? 0 : 1); dummy.updateMatrix(); matMesh.setMatrixAt(k, dummy.matrix);
        var br = calm ? 0 : Math.sin(t * 1.05 + (m.h % 60) / 18) * .5 + .5, style = ['bun', 'long', 'short'][m.h % 3], z = .92 + (m.h % 13) / 100, up = (1 - m.p) * .35;
        dummy.position.set(m.x, .04 + m.y + up, m.z + .12); dummy.rotation.y = ((m.h % 21) - 10) / 90; dummy.scale.set(m.p * z, m.p * z, m.p * z); dummy.updateMatrix();
        parts.legs.setMatrixAt(k, dummy.matrix); dummy.scale.y *= 1 + br * .018; dummy.scale.z *= 1 + br * .03; dummy.updateMatrix(); parts.top.setMatrixAt(k, dummy.matrix); parts.skin.setMatrixAt(k, dummy.matrix);
        ['bun', 'long', 'short'].forEach(function (x) { dummy.scale.setScalar(x === style ? m.p * z : 0); dummy.updateMatrix(); parts[x].setMatrixAt(k, dummy.matrix); });
      });
      matMesh.instanceMatrix.needsUpdate = true; Object.keys(parts).forEach(function (k) { parts[k].instanceMatrix.needsUpdate = true; });
      if (ring.visible) { var u = calm ? .3 : (t * .5) % 1; ring.scale.setScalar(.95 + u * .22); ring.material.opacity = calm ? .8 : .8 * (1 - u); }
      if (!calm) flames.forEach(function (f, k) { f.scale.y = 1.9 + Math.sin(t * 9 + k * 2) * .18; });
      sway += (want - sway) * (calm ? 1 : 1 - Math.exp(-dt * 3)); place(sway);
    }

    /* the camera always holds the whole room, whatever the shape of the space it is given */
    var dist = 10, look = new T.Vector3(), sway = 0, want = 0, base = new T.Vector3(DIR[0], DIR[1], DIR[2]).normalize(), dir = base.clone(), Y = new T.Vector3(0, 1, 0);
    var pts = [[-w - .12, -.2, h + .12], [w + .12, -.2, h + .12], [w + .12, -.2, -h], [-w - .1, H, -h], [w, H, -h], [-w - .1, H, h]].map(function (a) { return new T.Vector3(a[0], a[1], a[2]); });
    function place(a) { dir.copy(base).applyAxisAngle(Y, a); ctx.camera.position.copy(look).addScaledVector(dir, dist); ctx.camera.lookAt(look); ctx.camera.updateMatrixWorld(); }
    function fit() {
      var v = new T.Vector3(), right = new T.Vector3(), up = new T.Vector3(), lo = 3, hi = 80, k, span = function () { var b = [9, -9, 9, -9]; pts.forEach(function (p) { v.copy(p).project(ctx.camera); b[0] = Math.min(b[0], v.x); b[1] = Math.max(b[1], v.x); b[2] = Math.min(b[2], v.y); b[3] = Math.max(b[3], v.y); }); return b; };
      look.set(0, .6, 0);
      for (var pass = 0; pass < 4; pass++) {
        lo = 3; hi = 80; for (k = 0; k < 18; k++) { dist = (lo + hi) / 2; place(0); var b = span(); if (b[1] - b[0] > 1.93 || b[3] - b[2] > 1.93) lo = dist; else hi = dist; } dist = hi; place(0); b = span();
        var tan = Math.tan(ctx.camera.fov * Math.PI / 360) * dist; right.setFromMatrixColumn(ctx.camera.matrixWorld, 0); up.setFromMatrixColumn(ctx.camera.matrixWorld, 1);
        look.addScaledVector(right, (b[0] + b[1]) / 2 * tan * ctx.camera.aspect).addScaledVector(up, (b[2] + b[3]) / 2 * tan);
      }
      place(sway);
    }
    var ray = new T.Raycaster(), pt = new T.Vector2();
    function free(k) { return k >= 0 && mats[k] && !mats[k].blocked && (!mats[k].st || mats[k].st === 'sel'); }
    function move(e) {
      if (e.pointerType === 'touch') return;
      var b = ctx.el.getBoundingClientRect(); pt.set((e.clientX - b.left) / b.width * 2 - 1, -(e.clientY - b.top) / b.height * 2 + 1); want = pt.x * .07;
      if (!box.d.pick) return;
      ray.setFromCamera(pt, ctx.camera); var hit = ray.intersectObject(matMesh)[0], k = hit ? hit.instanceId : -1; hover = free(k) ? k : -1;
      ctx.el.style.cursor = hover >= 0 ? 'pointer' : ''; tip.hidden = !(k >= 0 && !mats[k].blocked);
      if (!tip.hidden) { var m = mats[k], v = new T.Vector3(m.x, .15, m.z).project(ctx.camera); tip.textContent = 'Mat ' + m.id + (m.st === 'mine' ? ', yours' : m.st === 'taken' ? ', taken' : m.st === 'sel' ? ', your pick' : ', free'); tip.style.left = (v.x + 1) / 2 * b.width + 'px'; tip.style.top = (1 - v.y) / 2 * b.height + 'px'; }
      if (box.h) box.h.redraw();
    }
    function out() { hover = -1; want = 0; tip.hidden = true; ctx.el.style.cursor = ''; if (box.h) box.h.redraw(); }
    ctx.el.addEventListener('pointermove', move); ctx.el.addEventListener('pointerleave', out);
    box.dress = dress; dress();
    var api = { frame: frame, resize: fit, dispose: function () { ctx.el.removeEventListener('pointermove', move); ctx.el.removeEventListener('pointerleave', out); tip.remove(); box.dress = null; } };
    api.pick = function (o, hit) { if (box.d.pick && box.onPick && free(hit.instanceId)) box.onPick(mats[hit.instanceId].id); };
    return api;
  }

  HBN.room = function (el, json, onPick) {
    var d = JSON.parse(json); d.blocked = d.blocked || []; d.taken = d.taken || []; d.rows = Math.max(1, d.rows || 1); d.cols = Math.max(1, d.cols || 1);
    var key = [d.rows, d.cols, d.blocked.join(), d.accent, d.loose].join('|'), box = el.__room, night = dark(el);
    el.setAttribute('role', 'img'); el.setAttribute('aria-label', d.label || 'The room and its mats');
    if (box && box.key === key && box.night === night && el.__nd) { box.d = d; box.onPick = onPick; still(el, d, night); if (box.dress) { box.dress(); box.h.redraw(); } return; }
    box = el.__room = { d: d, key: key, onPick: onPick, night: night, json: json };
    still(el, d, night);
    if (live.indexOf(el) < 0) live.push(el);
    if (window.ND) box.h = window.ND.stage(el, { fov: 26, camera: [5, 8, 9], look: [0, 0, 0], build: function (ctx) { return build(ctx, box); } });
  };
  /* Only the still picture (while the real room is being fetched). */
  HBN.sketch = function (el, json) { var d = JSON.parse(json); d.blocked = d.blocked || []; d.taken = d.taken || []; el.classList.add('nd-stage'); still(el, d, dark(el)); };
  /* light <-> dark while a room is on screen: draw it again in the new light */
  function relight() { live = live.filter(function (el) { return el.isConnected; }); live.forEach(function (el) { var b = el.__room; if (b && dark(el) !== b.night) HBN.room(el, JSON.stringify(b.d), b.onPick); }); }
  new MutationObserver(function () { setTimeout(relight, 60); }).observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'data-theme', 'style'] });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () { setTimeout(relight, 60); });
})();
