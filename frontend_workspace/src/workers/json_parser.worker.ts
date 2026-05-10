declare const self: DedicatedWorkerGlobalScope;
export {};

self.onmessage = (event) => {
  try {
    const parsed = JSON.parse(event.data as string);
    self.postMessage({ ok: true, data: parsed });
  } catch (error) {
    self.postMessage({ ok: false, error: "Invalid JSON" });
  }
};
