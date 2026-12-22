import type { Metadata } from 'next';
import 'maplibre-gl/dist/maplibre-gl.css';
import './globals.css';
import './mobile.css';

export const metadata: Metadata = {
  title: 'Bitcoin Network Observatory',
  description: 'Measured Bitcoin network intelligence: hashrate, pool concentration, reachable nodes, and block production.',
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
