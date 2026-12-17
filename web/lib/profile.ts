// Who the assistant is about. It is read straight from the backend's data/profile.json, which `start.py`
// writes after fetching GitHub. There is no profile API: the chat is the only thing the page asks the backend.
import { readFile } from "node:fs/promises";
import path from "node:path";

export type Profile = {
  name: string;
  full_name: string;
  heading_object: string; // "him", "her" or "them": only for the two main headings
  heading_possessive: string; // "his", "her" or "their"
  contact_label: string;
  contact_url: string;
};

// Shown only if data/profile.json has not been created yet (run `python3 start.py` in backend/).
const FALLBACK: Profile = {
  name: "this developer",
  full_name: "this developer",
  heading_object: "them",
  heading_possessive: "their",
  contact_label: "GitHub",
  contact_url: "",
};

const PRONOUNS: Record<string, [string, string]> = { he: ["him", "his"], she: ["her", "her"], they: ["them", "their"] };

const PROFILE_FILE = process.env.PROFILE_FILE ?? path.resolve(process.cwd(), "../backend/data/profile.json");

export async function loadProfile(): Promise<Profile> {
  try {
    const data = JSON.parse(await readFile(PROFILE_FILE, "utf-8"));
    const owner = data.owner ?? {};
    const github = data.github ?? {};
    const [object, possessive] = PRONOUNS[owner.pronoun] ?? PRONOUNS.they;
    const name = owner.short_name || github.name || github.username;
    const linkedin = owner.linkedin as string | undefined;
    return {
      name,
      full_name: owner.name || name,
      heading_object: object,
      heading_possessive: possessive,
      contact_label: linkedin ? "LinkedIn" : "GitHub",
      contact_url: linkedin || github.url || "",
    };
  } catch {
    return FALLBACK;
  }
}
