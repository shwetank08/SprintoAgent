import { Building2, GraduationCap, Inbox, LayoutDashboard, MessagesSquare, Settings2, type LucideIcon } from 'lucide-react';

// `short` is the label in the phone tab bar, where six tabs share 375px.
export const NAV: { to: string; label: string; short: string; icon: LucideIcon }[] = [
  { to: '/', label: 'Live Dashboard', short: 'Live', icon: LayoutDashboard },
  { to: '/review', label: 'Review Queue', short: 'Review', icon: Inbox },
  { to: '/prospects', label: 'Prospects', short: 'Prospects', icon: Building2 },
  { to: '/learning', label: 'Feedback Loop', short: 'Learning', icon: GraduationCap },
  { to: '/replies', label: 'Replies & Booking', short: 'Replies', icon: MessagesSquare },
  { to: '/settings', label: 'Settings', short: 'Settings', icon: Settings2 },
];
