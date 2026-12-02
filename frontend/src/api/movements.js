import { request } from "./client.js";

export function moveDesk(deskId, targetHeightMm) {
  return request("POST", `/desks/${encodeURIComponent(deskId)}/move`, { target_height_mm: targetHeightMm });
}

export function getMovement(batchId) {
  return request("GET", `/movements/${batchId}`);
}
