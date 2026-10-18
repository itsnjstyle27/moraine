import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { createHashRouter, RouterProvider } from 'react-router'
import { AppShell } from '@/components/layout/AppShell'
import { RouteError } from '@/components/layout/RouteError'
import { TooltipProvider } from '@/components/ui/primitives'
import { PageSpinner } from '@/components/layout/PageSpinner'

const ExplorePage = lazy(() => import('@/pages/ExplorePage'))
const ReplayPage = lazy(() => import('@/pages/ReplayPage'))
const ChangesPage = lazy(() => import('@/pages/ChangesPage'))
const MethodsPage = lazy(() => import('@/pages/MethodsPage'))
const NotFoundPage = lazy(() => import('@/pages/NotFoundPage'))

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: (count, error) => count < 2 && !(error instanceof Error && error.message.startsWith('Not found')) } },
})

function page(element: React.ReactNode) {
  return <Suspense fallback={<PageSpinner />}>{element}</Suspense>
}

// Hash routing: the app is a static build (GitHub Pages), which cannot rewrite deep links.
const router = createHashRouter([
  {
    element: <AppShell />,
    errorElement: <RouteError />,
    children: [
      { index: true, element: page(<ExplorePage />) },
      { path: 'lakes/:lakeId', element: page(<ExplorePage />) },
      { path: 'replay', element: page(<ReplayPage />) },
      { path: 'changes', element: page(<ChangesPage />) },
      { path: 'methods', element: page(<MethodsPage />) },
      { path: '*', element: page(<NotFoundPage />) },
    ],
  },
])

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <RouterProvider router={router} />
      </TooltipProvider>
    </QueryClientProvider>
  )
}
