import type { Metadata } from "next";
import Link from "next/link";
import { Geist, Geist_Mono } from "next/font/google";
import ThemeToggle, { THEME_INIT } from "./ThemeToggle";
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
    // data-theme is rendered rather than left off: every colour in globals.css
    // is scoped to a theme, so an unset attribute would serve an unstyled page
    // to anyone without JavaScript. THEME_INIT upgrades it from localStorage
    // during parse, before the body paints.
    //
    // suppressHydrationWarning covers exactly one intended mismatch: THEME_INIT
    // rewrites data-theme before React hydrates, so the server's "dark" and a
    // light reader's "light" disagree by design. Without it the only symptom
    // is a hydration error logged on every light-mode load, which buries real
    // ones. It suppresses this element only, not its children.
    <html
      lang="en"
      data-theme="dark"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <body className="min-h-full flex flex-col">
        {/* Not next/script: beforeInteractive does not block paint, which is
            the one thing this has to do. Inline and first in the body, it runs
            while the rest of the document is still being parsed. */}
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT }} />
        <header className="site-header">
          <Link href="/" className="brand">
            Black<span>start</span>
          </Link>
          <div className="header-meta">
            <span>249M observations · 2014–2025</span>
            <Link href="/methodology" className="header-link">
              Methodology
            </Link>
            <ThemeToggle />
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}
