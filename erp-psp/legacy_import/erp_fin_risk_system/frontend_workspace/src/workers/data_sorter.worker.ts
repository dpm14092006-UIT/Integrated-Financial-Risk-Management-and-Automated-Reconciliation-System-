declare const self: DedicatedWorkerGlobalScope;
export {};

type SortPayload = {
  items: Record<string, unknown>[];
  key: string;
};

self.onmessage = (event) => {
  const payload = event.data as SortPayload;
  const sorted = [...payload.items].sort((a, b) => {
    const left = a[payload.key];
    const right = b[payload.key];
    if (left === right) return 0;
    if (left == null) return 1;
    if (right == null) return -1;
    if (typeof left === "number" && typeof right === "number") return left - right;
    return String(left) < String(right) ? -1 : 1;
  });
  self.postMessage(sorted);
};
