import Chat from "@/components/chat";
import { loadProfile } from "@/lib/profile";

export const dynamic = "force-dynamic"; // read the profile on each visit, not at build time

export default async function Page() {
  return <Chat profile={await loadProfile()} />;
}
