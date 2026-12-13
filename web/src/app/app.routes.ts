import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () => import('./demo/demo.page').then((m) => m.DemoPage),
    title: 'doc-parser',
  },
  {
    path: 'app',
    loadComponent: () => import('./app-shell').then((m) => m.AppShell),
    children: [
      {
        path: '',
        loadComponent: () => import('./runs.page').then((m) => m.RunsPage),
        title: 'Runs · doc-parser',
      },
      {
        path: 'runs/:id',
        loadComponent: () => import('./run.page').then((m) => m.RunPage),
        title: 'Run · doc-parser',
      },
      {
        path: 'schemas',
        loadComponent: () => import('./schemas.page').then((m) => m.SchemasPage),
        title: 'Document types · doc-parser',
      },
      {
        path: 'report',
        loadComponent: () => import('./report.page').then((m) => m.ReportPage),
        title: 'Accuracy · doc-parser',
      },
    ],
  },
  // links from before the demo page
  { path: 'runs/:id', redirectTo: 'app/runs/:id' },
  { path: 'schemas', redirectTo: 'app/schemas' },
  { path: 'report', redirectTo: 'app/report' },
  { path: '**', redirectTo: '' },
];
