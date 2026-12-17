import type { Metadata, Viewport } from "next";
import { Sora } from "next/font/google";
import "./globals.css";
import { loadProfile } from "@/lib/profile";

const sora = Sora({ subsets: ["latin"] });

export async function generateMetadata(): Promise<Metadata> {
  const { name } = await loadProfile();
  return {
    title: `Ask about ${name}`,
    description: `Chat with an assistant about ${name}’s work.`,
  };
}

export const viewport: Viewport = { themeColor: "#07060f", colorScheme: "dark" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={sora.className}>
      <body>{children}</body>
    </html>
  );
}
