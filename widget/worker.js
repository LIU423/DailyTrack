import { handleRequest } from "./core.js";

export default {
  async fetch(request, env) {
    return handleRequest(request, env);
  },
};
