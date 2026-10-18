import { Compass } from 'lucide-react'
import { Link } from 'react-router'
import { Notice } from '@/components/ui/primitives'

export default function NotFoundPage() {
  return (
    <Notice title="Page not found" icon={<Compass className="h-6 w-6" />} className="h-full">
      <Link to="/" className="font-medium text-accent hover:underline">
        Back to the map
      </Link>
    </Notice>
  )
}
