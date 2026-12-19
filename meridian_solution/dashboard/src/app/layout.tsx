import type { Metadata } from "next";
import "./globals.css";
import Shell from "@/components/Shell";

export const metadata: Metadata = { title: "Project Meridian · Verify-Then-Fund", description: "Decision-intelligence cockpit for Apex Meridian Financial Group" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return <html lang="en"><body><Shell>{children}</Shell></body></html>;
}
