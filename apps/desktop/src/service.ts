import { invoke } from "@tauri-apps/api/core";

const writes = new Set(["plate.apply", "plate.template", "plate.batch", "document.create", "document.update", "document.export", "omics.template", "omics.analyze", "omics.export", "figure.create", "figure.update", "figure.export", "qpcr.analyze", "save", "undo", "plate.swap", "plate.lock", "plate.arrange", "mix.export", "plate.export"]);

export class ServiceError extends Error {
  constructor(code: string, readonly revision?: number, readonly detail?: string) {
    super(code);
  }
}

export async function call<T>(payload: { op: string } & Record<string, unknown>): Promise<T> {
  const request = writes.has(payload.op) ? { request_id: crypto.randomUUID(), ...payload } : payload;
  const result = JSON.parse(await invoke<string>("project", { request: JSON.stringify(request) }));
  if (result.error) throw new ServiceError(result.error, result.current?.revision ?? result.revision, result.message);
  return result;
}
