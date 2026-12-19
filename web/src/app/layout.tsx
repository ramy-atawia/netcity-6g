import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { BuildGuard } from "@/components/build-guard";
import { NETCITY_BUILD } from "@/lib/build-id";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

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
      <head>
        {/* Extra signal for stubborn mobile WebKits; real control is Cache-Control: no-store. */}
        <meta httpEquiv="Cache-Control" content="no-store" />
        <meta httpEquiv="Pragma" content="no-cache" />
      </head>
      <body className="min-h-full flex flex-col" data-netcity-build={NETCITY_BUILD}>
        <BuildGuard />
        {children}
      </body>
    </html>
  );
}
