import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'DataMedic', description: 'Diagnose. Clean. Trust your data.' };
export default function Layout({children}:{children:React.ReactNode}) { return <html lang="en"><body>{children}</body></html> }
