import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

/** Bump to force a fresh client deploy when Safari/iOS caches the shell. */
export const NETCITY_BUILD = "2026-12-19c";

export const metadata: Metadata = {
  title: "NetCity: grow a 6G network",
  description: "A small SimCity-style game: build 6G sites, collect taxes and grow your city within a budget.",
  other: {
    "x-netcity-build": NETCITY_BUILD,
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} dark h-full antialiased`}
    >
      <body className="min-h-full flex flex-col" data-netcity-build={NETCITY_BUILD}>
        {children}
      </body>
    </html>
  );
}
