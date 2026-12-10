import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', loadComponent: () => import('./runs.page').then((m) => m.RunsPage), title: 'Runs · doc-parser' },
  { path: 'runs/:id', loadComponent: () => import('./run.page').then((m) => m.RunPage), title: 'Run · doc-parser' },
  {
    path: 'schemas',
    loadComponent: () => import('./schemas.page').then((m) => m.SchemasPage),
    title: 'Document types · doc-parser',
  },
  { path: 'report', loadComponent: () => import('./report.page').then((m) => m.ReportPage), title: 'Accuracy · doc-parser' },
  { path: '**', redirectTo: '' },
];
