import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Skeaberg — AI-native research terminal",
  description: "NSE/BSE research terminal where every number carries provenance.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
