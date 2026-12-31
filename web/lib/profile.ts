// Who the assistant is about. The page asks the Python API for it (GET /api/v1/profile), the same way it asks
// for chat answers, so the web app never needs to see the backend's files and can run on another machine.
import { cache } from "react";
import { connection } from "next/server";
import { API_URL, apiHeaders } from "./api";

export type Profile = {
  name: string;
  full_name: string;
  heading_object: string; // "him", "her" or "them": only for the two main headings
  heading_possessive: string; // "his", "her" or "their"
  contact_label: string;
  contact_url: string;
  questions_recorded: boolean; // true when the API keeps a record of each question, so the page must say so
};

// Shown when the API is not reachable or has no profile yet.
const FALLBACK: Profile = {
  name: "this developer",
  full_name: "this developer",
  heading_object: "them",
  heading_possessive: "their",
  contact_label: "GitHub",
  contact_url: "",
  questions_recorded: false,
};

// cache() makes the layout and the page share one request per page view.
export const loadProfile = cache(async (): Promise<Profile> => {
  await connection(); // the profile changes after a refresh, so never render it at build time
  try {
    const reply = await fetch(`${API_URL}/api/v1/profile`, { headers: apiHeaders(), cache: "no-store", signal: AbortSignal.timeout(5_000) });
    if (!reply.ok) return FALLBACK;
    return { ...FALLBACK, ...(await reply.json()) };
  } catch (error) {
    console.error("Profile API unreachable", error);
    return FALLBACK;
  }
});
