import { handleRequest } from "../core.js";

export const config = { runtime: "edge" };

export default async function handler(request) {
  return handleRequest(request, process.env);
}
