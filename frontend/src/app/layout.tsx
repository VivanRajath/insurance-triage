import type { Metadata } from "next";
import { Public_Sans } from "next/font/google";
import "./globals.css";

const sans = Public_Sans({ variable: "--font-public", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Tarnfield Underwriting",
  description: "Submission intake and underwriting preparation",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={sans.variable}>
      <body>{children}</body>
    </html>
  );
}
