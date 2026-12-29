// Draws a part: a flat pattern as SVG, a solid with WebGL. Both sit straight on the page.

const SVG = "http://www.w3.org/2000/svg";

function node(name, attributes, parent) {
  const made = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) made.setAttribute(key, value);
  parent?.append(made);
  return made;
}

export function flat(shape, number) {
  const [w, h] = shape.size;
  const unit = Math.max(w, h * 1.2) / 100; // text and margins follow the part's size
  const left = 11 * unit, below = 12 * unit, edge = 2 * unit;
  const svg = node("svg", {
    viewBox: `${-left} ${-edge} ${w + left + edge} ${h + below + edge}`,
    "aria-hidden": "true",
  });
  const y = (v) => h - v;
  const path = shape.curves
    .map((c) => "M" + c.map(([a, b]) => `${a} ${y(b)}`).join("L") + (shape.closed ? "Z" : ""))
    .join("");
  node("path", { d: path, "fill-rule": "evenodd", class: shape.closed ? "sheet" : "sheet open" }, svg);
  for (const bend of shape.bends) {
    const [a, b] = [bend[0], bend.at(-1)];
    node("line", { x1: a[0], y1: y(a[1]), x2: b[0], y2: y(b[1]), class: "bend" }, svg);
  }
  const line = (x1, y1, x2, y2) => node("line", { x1, y1, x2, y2, class: "dimension" }, svg);
  const base = h + 5 * unit, side = -5 * unit, tick = 1.2 * unit;
  line(0, base, w, base);
  line(side, 0, side, h);
  for (const x of [0, w]) line(x - tick, base + tick, x + tick, base - tick);
  for (const v of [0, h]) line(side - tick, v + tick, side + tick, v - tick);
  const style = { "font-size": 4 * unit, "text-anchor": "middle" };
  node("text", { ...style, x: w / 2, y: base + 5 * unit }, svg).textContent = number(w);
  node("text", { ...style, transform: `translate(${side - 1.8 * unit} ${h / 2}) rotate(-90)` }, svg)
    .textContent = number(h);
  return svg;
}

const VERTEX = `attribute vec3 p; attribute vec3 n; uniform mat3 turn; uniform vec2 fit; uniform float near;
varying vec3 normal;
void main() { vec3 q = turn * p; normal = turn * n; gl_Position = vec4(q.xy * fit, -q.z * fit.y * 0.2 - near, 1.0); }`;
const FRAGMENT = `precision mediump float; varying vec3 normal; uniform vec4 colour; uniform float lit;
void main() { float light = 0.62 + 0.5 * abs(dot(normalize(normal + 1e-5), normalize(vec3(-0.35, 0.65, 0.7))));
gl_FragColor = vec4(colour.rgb * mix(1.0, light, lit), 1.0); }`;

export function solid(shape, label) {
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", label);
  const gl = canvas.getContext("webgl", { antialias: true, alpha: true });
  if (!gl) return null;

  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  gl.useProgram(program);

  const { points, faces } = shape;
  const at = (i) => points.slice(3 * i, 3 * i + 3);
  const surface = new Float32Array(faces.length * 6);
  for (let i = 0; i < faces.length; i += 3) {
    const [a, b, c] = [at(faces[i]), at(faces[i + 1]), at(faces[i + 2])];
    const u = b.map((v, k) => v - a[k]), v = c.map((q, k) => q - a[k]);
    const normal = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const size = Math.hypot(...normal) || 1;
    [a, b, c].forEach((p, k) => surface.set([...p, ...normal.map((x) => x / size)], (i + k) * 6));
  }
  const lines = (pairs) => new Float32Array(pairs.flatMap((i) => [...at(i), 0, 0, 1]));
  const buffer = (data) => {
    const made = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, made);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    return { made, count: data.length / 6 };
  };
  const parts = { surface: buffer(surface), edges: buffer(lines(shape.edges)), open: buffer(lines(shape.open)) };
  const where = Object.fromEntries(["turn", "fit", "near", "colour", "lit"].map((n) => [n, gl.getUniformLocation(program, n)]));
  const inputs = [gl.getAttribLocation(program, "p"), gl.getAttribLocation(program, "n")];
  inputs.forEach((i) => gl.enableVertexAttribArray(i));

  let spin = -0.6, tilt = -1.02;
  const radius = Math.hypot(...shape.size) / 2;

  function render() {
    const ratio = Math.min(devicePixelRatio || 1, 2);
    const [w, h] = [canvas.clientWidth * ratio, canvas.clientHeight * ratio];
    if (!w || !h) return;
    if (canvas.width !== Math.round(w) || canvas.height !== Math.round(h)) {
      canvas.width = Math.round(w);
      canvas.height = Math.round(h);
    }
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    const [cs, ss, ct, st] = [Math.cos(spin), Math.sin(spin), Math.cos(tilt), Math.sin(tilt)];
    gl.uniformMatrix3fv(where.turn, false, [cs, ss * ct, ss * st, -ss, cs * ct, cs * st, 0, -st, ct]);
    const scale = 0.97 * Math.min(w, h * 1.12) / radius;
    gl.uniform2f(where.fit, scale / w, scale / h);
    const paint = (part, mode, colour, near, lit) => {
      if (!part.count) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, part.made);
      inputs.forEach((i, k) => gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 24, k * 12));
      gl.uniform4f(where.colour, ...colour, 1);
      gl.uniform1f(where.near, near);
      gl.uniform1f(where.lit, lit);
      gl.drawArrays(mode, 0, part.count);
    };
    paint(parts.surface, gl.TRIANGLES, [0.5, 0.61, 0.45], 0, 1);
    paint(parts.edges, gl.LINES, [0.953, 0.969, 0.937], 0.0015, 0);
    paint(parts.open, gl.LINES, [0.973, 0.886, 0.478], 0.004, 0);
  }

  let last = null;
  canvas.addEventListener("pointerdown", (e) => {
    last = [e.clientX, e.clientY];
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!last) return;
    spin += (e.clientX - last[0]) * 0.01;
    if (e.pointerType === "mouse") tilt = Math.min(0, Math.max(-Math.PI, tilt + (e.clientY - last[1]) * 0.01));
    last = [e.clientX, e.clientY];
    render();
  });
  for (const end of ["pointerup", "pointercancel"]) canvas.addEventListener(end, () => (last = null));
  const observer = new ResizeObserver(render);
  observer.observe(canvas);
  canvas.release = () => {
    observer.disconnect();
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  };
  return canvas;
}
