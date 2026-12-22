import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router-dom';
import './index.css';
import { AppShell } from './layouts/AppShell';
import { ToastProvider, WorkspaceProvider } from './lib/store';
import { Live } from './pages/Live';

// Pages other than Live (the home page) load on first visit; the chart library only loads with the Feedback Loop.
const page = (load: () => Promise<{ Component: React.ComponentType }>) => ({ lazy: load });
const Review = page(() => import('./pages/Review').then((m) => ({ Component: m.Review })));
const Prospects = page(() => import('./pages/Prospects').then((m) => ({ Component: m.Prospects })));
const ProspectDetail = page(() => import('./pages/ProspectDetail').then((m) => ({ Component: m.ProspectDetail })));
const Learning = page(() => import('./pages/Learning').then((m) => ({ Component: m.Learning })));
const Replies = page(() => import('./pages/Replies').then((m) => ({ Component: m.Replies })));
const Settings = page(() => import('./pages/Settings').then((m) => ({ Component: m.Settings })));
const NotFound = page(() => import('./pages/NotFound').then((m) => ({ Component: m.NotFound })));

const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <Live /> },
      { path: 'overview', element: <Navigate to="/" replace /> },   // the old Overview is now part of Live
      { path: 'review', ...Review },
      { path: 'prospects', ...Prospects },
      { path: 'prospects/:id', ...ProspectDetail },
      { path: 'learning', ...Learning },
      { path: 'replies', ...Replies },
      { path: 'settings', ...Settings },
      { path: '*', ...NotFound },
    ],
  },
]);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ToastProvider>
      <WorkspaceProvider>
        <RouterProvider router={router} />
      </WorkspaceProvider>
    </ToastProvider>
  </StrictMode>,
);
