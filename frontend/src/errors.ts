import { ApiError } from "./api";

export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Cannot reach the server.");
