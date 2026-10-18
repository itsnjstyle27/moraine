import { TriangleAlert } from 'lucide-react'
import { isRouteErrorResponse, Link, useRouteError } from 'react-router'
import { Notice } from '@/components/ui/primitives'

export function RouteError() {
  const error = useRouteError()
  const message = isRouteErrorResponse(error)
    ? `${error.status} ${error.statusText}`
    : error instanceof Error
      ? error.message
      : 'Unknown error'
  return (
    <div className="flex h-full items-center justify-center bg-page">
      <Notice title="Something went wrong" icon={<TriangleAlert className="h-6 w-6" />}>
        <p className="font-mono text-xs break-all">{message}</p>
        <p className="mt-3">
          <Link to="/" className="font-medium text-accent hover:underline">
            Back to the map
          </Link>
        </p>
      </Notice>
    </div>
  )
}
