import { invoke } from "@tauri-apps/api/core";

const writes = new Set(["save", "undo", "plate.swap", "plate.lock", "plate.arrange", "mix.export"]);

export class ServiceError extends Error {
  constructor(code: string, readonly revision?: number) {
    super(code);
  }
}

export async function call<T>(payload: { op: string } & Record<string, unknown>): Promise<T> {
  const request = writes.has(payload.op) ? { request_id: crypto.randomUUID(), ...payload } : payload;
  const result = JSON.parse(await invoke<string>("project", { request: JSON.stringify(request) }));
  if (result.error) throw new ServiceError(result.error, result.current?.revision ?? result.revision);
  return result;
}
