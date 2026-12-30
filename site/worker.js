// Runs one script per message in a fresh WebAssembly instance with a minimal WASI shim.
let modulePromise;
function load() {
  modulePromise ??= fetch("playground.wasm").then(async (r) => {
    if (!r.ok) throw new Error("could not download the interpreter");
    return WebAssembly.compile(await r.arrayBuffer());
  });
  return modulePromise;
}

class Exit extends Error {}

export async function runScript(module, source) {
  const input = new TextEncoder().encode(source);
  let at = 0;
  const chunks = [];
  let memory;
  const view = () => new DataView(memory.buffer);
  const bytes = () => new Uint8Array(memory.buffer);
  const wasi = {
    fd_read(fd, iovs, count, nread) {
      const v = view();
      let total = 0;
      for (let i = 0; i < count; i++) {
        const ptr = v.getUint32(iovs + i * 8, true);
        const len = v.getUint32(iovs + i * 8 + 4, true);
        const part = input.subarray(at, at + len);
        bytes().set(part, ptr);
        at += part.length;
        total += part.length;
      }
      v.setUint32(nread, total, true);
      return 0;
    },
    fd_write(fd, iovs, count, nwritten) {
      const v = view();
      let total = 0;
      for (let i = 0; i < count; i++) {
        const ptr = v.getUint32(iovs + i * 8, true);
        const len = v.getUint32(iovs + i * 8 + 4, true);
        if (fd === 1) chunks.push(bytes().slice(ptr, ptr + len));
        total += len;
      }
      v.setUint32(nwritten, total, true);
      return 0;
    },
    clock_time_get(id, precision, out) {
      view().setBigUint64(out, BigInt(Math.round(performance.now() * 1e6)), true);
      return 0;
    },
    random_get(ptr, len) {
      crypto.getRandomValues(bytes().subarray(ptr, ptr + len));
      return 0;
    },
    proc_exit(code) {
      throw new Exit(String(code));
    },
  };
  for (const pair of ["args", "environ"]) {
    wasi[`${pair}_sizes_get`] = (n, size) => {
      view().setUint32(n, 0, true);
      view().setUint32(size, 0, true);
      return 0;
    };
    wasi[`${pair}_get`] = () => 0;
  }
  const imports = {};
  for (const { module: ns, name } of WebAssembly.Module.imports(module)) {
    (imports[ns] ??= {})[name] = wasi[name] ?? (() => 52); // 52: not supported
  }
  const instance = await WebAssembly.instantiate(module, imports);
  memory = instance.exports.memory;
  try {
    instance.exports._start();
  } catch (e) {
    if (!(e instanceof Exit)) throw e;
  }
  const text = await new Blob(chunks).text();
  if (!text) throw new Error("the interpreter returned nothing");
  return JSON.parse(text);
}

if (typeof WorkerGlobalScope !== "undefined") {
  self.onmessage = async ({ data }) => {
    try {
      self.postMessage({ id: data.id, result: await runScript(await load(), data.source) });
    } catch (e) {
      self.postMessage({ id: data.id, failure: String(e.message ?? e) });
    }
  };
}
