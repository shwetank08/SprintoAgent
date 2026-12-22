import { Building2, GraduationCap, Inbox, LayoutDashboard, MessagesSquare, Settings2, type LucideIcon } from 'lucide-react';

// `short` is the label in the phone tab bar, where six tabs share 375px.
export const NAV: { to: string; label: string; short: string; icon: LucideIcon }[] = [
  { to: '/', label: 'Home', short: 'Home', icon: LayoutDashboard },
  { to: '/review', label: 'Emails to approve', short: 'Approve', icon: Inbox },
  { to: '/prospects', label: 'Companies', short: 'Companies', icon: Building2 },
  { to: '/learning', label: 'What it learned', short: 'Learning', icon: GraduationCap },
  { to: '/replies', label: 'Replies & meetings', short: 'Replies', icon: MessagesSquare },
  { to: '/settings', label: 'How it decides', short: 'Rules', icon: Settings2 },
];
