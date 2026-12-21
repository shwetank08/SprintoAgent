import { Building2, GraduationCap, Inbox, LayoutDashboard, MessagesSquare, Settings2, type LucideIcon } from 'lucide-react';

export const NAV: { to: string; label: string; icon: LucideIcon }[] = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/review', label: 'Review Queue', icon: Inbox },
  { to: '/prospects', label: 'Prospects', icon: Building2 },
  { to: '/learning', label: 'Feedback Loop', icon: GraduationCap },
  { to: '/replies', label: 'Replies & Booking', icon: MessagesSquare },
  { to: '/settings', label: 'Settings', icon: Settings2 },
];
