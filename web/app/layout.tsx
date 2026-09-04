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

const TITLE = "Blackstart — the counties America's outage record cannot see";
const DESCRIPTION =
  "America's only national power-outage archive is scraped from utilities' own " +
  "outage maps, so a utility that publishes nothing produces no outages. " +
  "Across 249 million observations, coverage turns out to be graded by who owns " +
  "the wires — not by how rich the county is.";

export const metadata: Metadata = {
  // metadataBase resolves the relative OG image path below to an absolute URL.
  // Without it Next warns at build and social scrapers, which do not resolve
  // relative URLs, silently show no preview image at all.
  metadataBase: new URL("https://blackstart.vercel.app"),
  title: {
    default: TITLE,
    template: "%s · Blackstart",
  },
  description: DESCRIPTION,
  applicationName: "Blackstart",
  authors: [{ name: "Muhammad Haris" }],
  keywords: [
    "power outages",
    "electricity reliability",
    "EAGLE-I",
    "survival analysis",
    "data journalism",
    "energy equity",
  ],
  openGraph: {
    type: "website",
    title: TITLE,
    description: DESCRIPTION,
    siteName: "Blackstart",
    locale: "en_US",
    images: [
      {
        url: "/og.png",
        width: 1200,
        height: 630,
        alt: "A map of United States counties shaded by how much of the 2014–2025 outage record they appear in, with the never-observed counties hatched.",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: TITLE,
    description: DESCRIPTION,
    images: ["/og.png"],
  },
  robots: { index: true, follow: true },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
