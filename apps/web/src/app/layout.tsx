import type { Metadata } from "next";
import type { ReactNode } from "react";
import { FirebaseAuthProvider } from "./providers/firebase-auth";
import "./globals.css";

export const metadata: Metadata = {
  title: "Social Quiz | Learn something new today",
  description:
    "A knowledge-first social quiz platform for everyday learning and exam preparation.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <FirebaseAuthProvider>{children}</FirebaseAuthProvider>
      </body>
    </html>
  );
}
