import { Dialog } from 'radix-ui'
import { Menu, Moon, Sun, X } from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { useManifest } from '@/data/api'
import { cn } from '@/lib/cn'
import { useTheme } from '@/lib/theme'
import { Button, Tooltip } from '@/components/ui/primitives'
import { LogoMark } from './Logo'

const NAV = [
  { to: '/', label: 'Explore', end: true },
  { to: '/replay', label: 'South Lhonak replay' },
  { to: '/changes', label: 'Changes' },
  { to: '/methods', label: 'Methods & data' },
] as const

function NavItems({ onNavigate, vertical = false }: { onNavigate?: () => void; vertical?: boolean }) {
  const location = useLocation()
  return (
    <nav aria-label="Main" className={cn('flex', vertical ? 'flex-col gap-1' : 'items-center gap-0.5')}>
      {NAV.map((item) => {
        // "Explore" stays active on lake profile routes, which live on the map view.
        const exploreActive = item.to === '/' && location.pathname.startsWith('/lakes/')
        return (
          <NavLink
            key={item.to}
            to={item.to}
            end={'end' in item ? item.end : false}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                'rounded-lg px-3 py-1.5 text-[13px] font-medium transition-colors',
                vertical && 'py-2.5 text-base',
                isActive || exploreActive ? 'bg-accent-soft text-ink' : 'text-ink-2 hover:bg-surface-2 hover:text-ink',
              )
            }
          >
            {item.label}
          </NavLink>
        )
      })}
    </nav>
  )
}

function ThemeToggle() {
  const { theme, toggle } = useTheme()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <Tooltip content={`Switch to ${next} theme`} side="bottom">
      <Button variant="ghost" size="icon" onClick={toggle} aria-label={`Switch to ${next} theme`}>
        {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </Button>
    </Tooltip>
  )
}

export function AppShell() {
  const { data: manifest } = useManifest()
  const [menuOpen, setMenuOpen] = useState(false)

  return (
    <div className="flex h-full flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <header className="z-30 flex h-14 shrink-0 items-center gap-3 border-b border-line bg-surface px-3 sm:px-4">
        <NavLink to="/" className="flex items-center gap-2.5 rounded-lg pr-1" aria-label="Moraine home">
          <LogoMark className="h-7 w-7" />
          <span className="text-[15px] font-semibold tracking-tight">Moraine</span>
        </NavLink>
        {manifest ? (
          <span className="hidden truncate rounded-md border border-line px-2 py-0.5 text-xs text-ink-2 md:inline">
            {manifest.region.title}
          </span>
        ) : null}
        <div className="ml-2 hidden lg:block">
          <NavItems />
        </div>
        <div className="ml-auto flex items-center gap-1">
          {manifest ? (
            <span className="hidden text-xs text-muted xl:inline">
              Data {manifest.region.first_year}–{manifest.region.last_year} · updated{' '}
              {new Date(manifest.generated_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}
            </span>
          ) : null}
          <ThemeToggle />
          <Dialog.Root open={menuOpen} onOpenChange={setMenuOpen}>
            <Dialog.Trigger asChild>
              <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu">
                <Menu className="h-5 w-5" />
              </Button>
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[2px]" />
              <Dialog.Content className="fixed inset-y-0 right-0 z-50 flex w-72 flex-col gap-4 border-l border-line bg-surface p-4 shadow-panel">
                <div className="flex items-center justify-between">
                  <Dialog.Title className="text-sm font-semibold">Menu</Dialog.Title>
                  <Dialog.Close asChild>
                    <Button variant="ghost" size="icon" aria-label="Close menu">
                      <X className="h-5 w-5" />
                    </Button>
                  </Dialog.Close>
                </div>
                <Dialog.Description className="sr-only">Site navigation</Dialog.Description>
                <NavItems vertical onNavigate={() => setMenuOpen(false)} />
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
        </div>
      </header>
      <main id="main" className="relative min-h-0 flex-1">
        <Outlet />
      </main>
    </div>
  )
}
