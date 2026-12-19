import { createBrowserRouter, Navigate } from 'react-router-dom'
import LoginPage from '../auth/LoginPage'
import ProtectedRoute from '../auth/ProtectedRoute'
import ForbiddenPage from '../pages/ForbiddenPage'
import NotFoundPage from '../pages/NotFoundPage'

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: <ProtectedRoute />,
    hydrateFallbackElement: <div role="status">正在加载编辑器…</div>,
    children: [
    {
      path: '/app',
      lazy: async () => {
        const { default: Component } = await import('./layout/EnterpriseRoute')
        return { Component }
      },
      children: [{
        index: true,
        element: <Navigate to="documents" replace />,
      }, {
        path: 'dashboard',
        lazy: async () => {
          const { default: Component } = await import('../features/dashboard/DashboardPage')
          return { Component }
        },
      }, {
        path: 'documents',
        lazy: async () => {
          const { default: Component } = await import('../features/documents/DocumentManagementPage')
          return { Component }
        },
      }, {
        path: 'tenders',
        lazy: async () => {
          const { default: Component } = await import('../features/tenders/TenderPreviewPage')
          return { Component }
        },
      }, {
        path: 'tenders/workspace',
        lazy: async () => {
          const { default: Component } = await import('../features/tenders/workspace/TenderWorkspacePage')
          return { Component }
        },
      }, {
        path: 'retrieval',
        lazy: async () => {
          const { default: Component } = await import('../features/retrieval/RetrievalPage')
          return { Component }
        },
      }, {
        path: 'generate',
        lazy: async () => {
          const { default: Component } = await import('../features/generation/GenerationPage')
          return { Component }
        },
      }, {
        path: 'validation',
        lazy: async () => {
          const { default: Component } = await import('../features/validation/ValidationPage')
          return { Component }
        },
      }, {
        path: 'knowledge',
        lazy: async () => {
          const { default: Component } = await import('../features/knowledge/KnowledgeWorkspacePage')
          return { Component }
        },
      }, {
        path: 'tasks',
        lazy: async () => {
          const { default: Component } = await import('../features/operations/TasksPage')
          return { Component }
        },
      }, {
        path: 'approvals',
        lazy: async () => {
          const { default: Component } = await import('../features/operations/ApprovalsPage')
          return { Component }
        },
      }],
    },
    {
      path: '/editor',
      lazy: async () => {
        const { default: Component } = await import('../features/legacy-editor/LegacyEditorPage')
        return { Component }
      },
    },
    {
      path: '/legacy/editor',
      lazy: async () => {
        const { default: Component } = await import('../features/legacy-editor/LegacyEditorPage')
        return { Component }
      },
    },
    ],
  },
  { path: '/403', element: <ForbiddenPage /> },
  { path: '/', element: <Navigate to="/app/documents" replace /> },
  { path: '*', element: <NotFoundPage /> },
])
